"""Pack ComfyUI's H3 conditioning and latents for Tela's DiT replay input."""
import torch


VIDEO_SHIFT = 12.0
AUDIO_SHIFT = 3.0
SEGMENT_KINDS = ("text", "cond", "cond_audio", "ref_img", "ref_audio", "audio", "video")


def video_geometry(video):
    t, h, w = video.shape[-3:]
    if t < 2 or (t - 2) % 5:
        raise ValueError("Use an H3 video latent with 5 × n + 2 temporal slices.")
    return w * 16, h * 16, (t - 2) // 5 * 17 + 5


def sampling_profile(sampler, steps, denoise, video_shift=VIDEO_SHIFT):
    if sampler == "pika_6":
        if denoise != 1.0:
            raise ValueError("The fixed Pika 6-step schedule uses denoise 1. Use Euler or LCM for a partial schedule.")
        return "lcm", torch.tensor([1, 0.972973, 0.923077, 0.8, 0.571429, 0.333333, 0])
    return sampler, simple_refine_sigmas(steps, denoise, video_shift)


def simple_refine_sigmas(steps, denoise, video_shift=VIDEO_SHIFT):
    if not 0 < denoise <= 1 or steps < 1:
        raise ValueError("Tela refine needs positive steps and a denoise value in (0, 1].")
    total = int(steps / denoise)
    indices = torch.arange(total - steps, total, dtype=torch.float64)
    timesteps = indices * (1000 / total)
    # Match ComfyUI's simple scheduler on the H3 table. At denoise values
    # below the table's resolution, keep the tail strictly decreasing.
    if total <= 1000:
        timesteps = timesteps.floor()
    time = (1.0 - timesteps / 1000).float()
    sigmas = (time * video_shift) / (1.0 + (video_shift - 1.0) * time)
    return torch.cat((sigmas, torch.zeros(1)))


def make_start(clean, sigma, seed):
    rng = torch.Generator("cpu").manual_seed(seed)
    noise = torch.randn(clean.shape, generator=rng, dtype=torch.float32)
    return torch.lerp(clean, noise, sigma), noise


def split_latents(samples):
    latents = samples["samples"]
    if samples.get("noise_mask") is not None:
        raise ValueError("Tela Refine Latent refines the full frame. Remove the input noise mask.")
    video, audio = latents.tensors if latents.is_nested else (latents, None)
    if video.ndim != 5 or video.shape[0] != 1 or video.shape[1] != 24:
        raise ValueError("Tela refine needs one H3 video latent shaped [1, 24, T, H, W].")
    if min(video.shape[2:]) <= 0 or video.shape[-2] % 2 or video.shape[-1] % 2:
        raise ValueError("The H3 latent canvas must have positive dimensions and an even patch grid.")
    if audio is not None and (audio.ndim != 4 or audio.shape[:3] != (1, 32, 2)):
        raise ValueError("The optional H3 audio latent must have shape [1, 32, 2, T].")
    return video, audio


def condition_rows(latents, pack, width, strength, seed):
    rows = []
    for item in latents:
        row = pack(item.detach().to(device="cpu", dtype=torch.float32))
        if strength < 1.0:
            row = make_start(row, 1.0 - strength, seed)[0]
        rows.append(row)
    return torch.cat(rows) if rows else torch.empty((0, width))


def build_request(video, audio, positive, sigmas, seed, sampler="euler", video_shift=VIDEO_SHIFT):
    from comfy.ldm.minimax.model import (
        AUDIO_COND_TIMESTEP, VISUAL_COND_TIMESTEP, PackedLayout, pack_audio, patchify_video,
    )

    if len(positive) != 1:
        raise ValueError("Tela refine needs one MiniMax H3 positive conditioning entry.")
    text, metadata = positive[0]
    if text.ndim != 3 or text.shape[0] != 1 or text.shape[-1] != 5120 or not text.shape[1]:
        raise ValueError("Connect positive conditioning from a MiniMax H3 text encoder.")

    clean = video[0].detach().to(device="cpu", dtype=torch.float32)
    audio_scale = video_shift / AUDIO_SHIFT
    audio_clean = (audio[0].detach().to(device="cpu", dtype=torch.float32) * audio_scale
                   if audio is not None else torch.empty((32, 2, 0)))
    t, h, w = clean.shape[1:]
    refs = metadata.get("minimax_refs") or []
    keyframes = metadata.get("minimax_keyframes") or []
    text_rows = text.shape[1]
    layout = PackedLayout(text_rows, t, h, w, audio_clean.shape[-1], keyframes=keyframes, refs=refs)
    visual_latents = [item["latent"] for item in (*keyframes, *refs) if item.get("latent") is not None]
    audio_latents = [item["audio_latent"] for item in (*keyframes, *refs) if item.get("audio_latent") is not None]
    grids = {
        "cond": iter((item["latent"].shape[2], h // 2, w // 2)
                     for item in keyframes if item.get("latent") is not None),
        "ref_img": iter((item.get("latent_t", 1), item["latent_h"] // 2, item["latent_w"] // 2)
                        for item in refs if item["kind"] in ("image", "video", "video_audio")),
        "video": iter(((t, h // 2, w // 2),)),
    }
    segments = [[start, end, SEGMENT_KINDS.index(kind), *(next(grids[kind]) if kind in grids else (0, 0, 0))]
                for start, end, kind in layout.segments]
    tags = metadata.get("minimax_token_tags")
    tags = tags.detach().reshape(-1).to(device="cpu", dtype=torch.uint8) if tags is not None else torch.ones(text_rows, dtype=torch.uint8)
    visual_aug = float(metadata.get("minimax_visual_cond_noise_aug", VISUAL_COND_TIMESTEP))
    audio_aug = float(metadata.get("minimax_audio_cond_noise_aug", AUDIO_COND_TIMESTEP))
    start, noise = make_start(clean, sigmas[0], seed)
    audio_start, audio_noise = make_start(audio_clean, sigmas[0], (seed + 1) % (1 << 64))
    step_count = len(sigmas) - 2 if sampler == "lcm" else 0
    rng = torch.Generator("cpu").manual_seed((seed + 2) % (1 << 64))

    request = dict(
        segments=torch.tensor(segments, dtype=torch.int32), positions=layout.position_ids,
        tags=tags, text=text[0].detach().to(device="cpu", dtype=torch.bfloat16),
        cond_video=condition_rows(visual_latents, patchify_video, 96, visual_aug, seed),
        cond_audio=condition_rows(audio_latents, pack_audio, 32, audio_aug, (seed + 1) % (1 << 64)),
        visual_aug=torch.tensor(visual_aug), audio_aug=torch.tensor(audio_aug),
        video=start, clean_video=clean, noise_video=noise, mask_video=torch.empty(0),
        video_t=torch.tensor(t, dtype=torch.int32), video_h=torch.tensor(h, dtype=torch.int32),
        video_w=torch.tensor(w, dtype=torch.int32),
        audio=audio_start, clean_audio=audio_clean, noise_audio=audio_noise,
        mask_audio=torch.zeros_like(audio_clean) if audio_clean.numel() else torch.empty(0),
        audio_t=torch.tensor(audio_clean.shape[-1], dtype=torch.int32), audio_scale=torch.tensor(audio_scale),
        step_noise_video=torch.randn((step_count, *clean.shape), generator=rng),
        step_noise_audio=torch.randn((step_count, *audio_clean.shape), generator=rng),
        sigmas=sigmas, sampler=torch.tensor(list(sampler.encode("ascii")), dtype=torch.uint8),
        shift_video=torch.tensor(video_shift), shift_audio=torch.tensor(AUDIO_SHIFT),
    )
    return {key: value.contiguous() for key, value in request.items()}
