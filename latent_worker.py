"""Run Tela's H3 ABI in a separate process and transfer its native video latent."""

from contextlib import nullcontext
import ctypes as c
import json
import os
from pathlib import Path
import re
import sys


RGB = c.POINTER(c.c_uint8)
PCM = c.POINTER(c.c_float)
PIKA_KNOTS = "1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0"
SUPPORTED_H3_ABIS = (2, 4)


class Picture(c.Structure):
    _fields_ = [
        ("rgb", RGB), ("width", c.c_int), ("height", c.c_int),
        ("megapixels", c.c_double),
    ]


class Inputs(c.Structure):
    _fields_ = [
        ("guide", RGB), ("guide_frames", c.c_int), ("guide_width", c.c_int),
        ("guide_height", c.c_int), ("guide_fps", c.c_float),
        ("sheet", RGB), ("sheet_width", c.c_int), ("sheet_height", c.c_int),
        ("prompt", c.c_char_p), ("audio", PCM), ("audio_samples", c.c_int),
        ("audio_rate", c.c_int), ("audio_channels", c.c_int),
        ("width", c.c_int), ("height", c.c_int), ("frames", c.c_int),
        ("seed", c.c_uint64), ("request", c.c_char_p),
        ("sheets", c.POINTER(Picture)), ("sheet_count", c.c_int),
        ("prompt_neg", c.c_char_p), ("cfg_scale", c.c_float),
    ]


class GuideVideo(c.Structure):
    _fields_ = [
        ("rgb", RGB), ("frames", c.c_int), ("width", c.c_int), ("height", c.c_int),
        ("fps", c.c_float), ("megapixels", c.c_double), ("audio", PCM),
        ("audio_samples", c.c_int), ("audio_rate", c.c_int), ("audio_channels", c.c_int),
    ]


class InputsV4(Inputs):
    _fields_ = [("guides", c.POINTER(GuideVideo)), ("guide_count", c.c_int)]


class OutputSpec(c.Structure):
    _fields_ = [
        ("fps", c.c_float), ("latent_c", c.c_int), ("latent_t", c.c_int),
        ("latent_h", c.c_int), ("latent_w", c.c_int), ("family", c.c_char_p),
    ]


class Outputs(c.Structure):
    _fields_ = [
        ("frames", RGB), ("frame_count", c.c_int), ("width", c.c_int),
        ("height", c.c_int), ("audio", PCM), ("audio_samples", c.c_int),
        ("audio_rate", c.c_int), ("latent", PCM), ("latent_floats", c.c_size_t),
        ("is_cache_hit", c.c_int), ("encode_ms", c.c_double), ("pack_ms", c.c_double),
        ("sample_ms", c.c_double), ("decode_ms", c.c_double), ("restore_ms", c.c_double),
        ("step_ms", c.POINTER(c.c_double)), ("steps", c.c_int), ("peak_bytes", c.c_size_t),
    ]


class ProgressPrefix(c.Structure):
    _fields_ = [
        ("stage", c.c_int), ("step", c.c_int), ("steps", c.c_int),
        ("block", c.c_int), ("blocks", c.c_int),
    ]


PROGRESS_FN = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(ProgressPrefix))


def progress_units(stage: int, step: int, steps: int, block: int, blocks: int, fallback_steps: int) -> tuple[int, int]:
    total_steps = max(1, steps or fallback_steps)
    total = total_steps * 10 + 2
    if stage <= 0:
        return 0, total
    if stage in (1, 2):
        return 1, total
    if stage == 3:
        frac = min(1.0, max(0.0, block / max(1, blocks)))
        return min(total - 1, 1 + int((max(0, step) + frac) * 10)), total
    if stage == 4:
        return min(total - 1, 1 + (max(0, step) + 1) * 10), total
    if stage == 5:
        return total - 1, total
    if stage in (6, 7):
        return total, total
    return 0, total


class RenderProgress:
    def __init__(self, steps: int, log_path: Path, abi: int = 2):
        self.steps = steps
        self.log_path = log_path
        self.abi = abi
        self.windowed = False

    def update(self, stage: int, step: int, steps: int, block: int, blocks: int) -> tuple[int, int] | None:
        if self.abi == 4:
            if stage == 2:
                self.windowed = steps > self.steps
                self.steps = steps or self.steps
        elif stage == 2:  # ABI 2 logs the plan before emitting SAMPLE_START.
            self.steps = steps or self.steps
            try:
                with self.log_path.open(encoding="utf-8", errors="replace") as log:
                    for line in log:
                        if not line.startswith("context_window "):
                            continue
                        plan = re.search(r"\bwindows=(\d+)\b.*\bblend=(pin|average)\b", line)
                        if plan:
                            self.windowed = int(plan[1]) > 1
                            if plan[2] == "pin":
                                self.steps *= int(plan[1])
                        break
            except OSError:
                pass
        elif stage == 4 and steps > self.steps:
            self.windowed = True
            self.steps = steps

        if stage == 3 and self.windowed:
            return None

        # Before SAMPLE_START the total is tentative. Keep its progress at zero.
        return progress_units(stage if stage >= 2 else 0, step, self.steps, block, blocks, self.steps)


def video_shape(width, height, frames, latent_floats):
    if width < 32 or height < 32 or width % 32 or height % 32 or frames < 5 or (frames - 5) % 17:
        raise RuntimeError(f"Tela returned invalid video latent dimensions: {width}x{height}, {frames} frames")
    shape = (24, ((frames - 5) // 17) * 5 + 2, height // 16, width // 16)
    if shape[0] * shape[1] * shape[2] * shape[3] != latent_floats:
        raise RuntimeError(f"Tela returned {latent_floats} floats for video latent {shape}")
    return shape


def pika_options(job, abi=2):
    loras = [f"{job['lora']}:1.0:branch"]
    loras.extend(f"{item['path']}:{item['strength']:g}:{item['mode']}" for item in job.get("extra_loras", ()))
    return generation_options(dict(job, sampler="lcm", knots=PIKA_KNOTS, loras=loras), abi)


def generation_options(job, abi=2):
    knots = job["knots"]
    options = [
        f"checkpoint={job['checkpoint']}", f"text-encoder={job['text_encoder']}",
        f"video-vae={job['video_vae']}", f"video-vae-decode={job['video_vae']}",
        f"audio-vae={job['audio_vae']}", f"tokenizer={job['tokenizer']}",
        f"vram-budget={job['vram_budget']}", f"sampler={job['sampler']}",
    ]
    # In ABI 4, a positive steps option clears explicit knots during engine configuration.
    if not job.get("explicit_schedule"):
        options.append(f"steps={len(knots.split(',')) - 1}")
    options.extend((
        f"knots={knots}", f"shift={job.get('shift', '12/3')}", f"audio={job.get('audio_mode', 'generate')}",
        "preview=off", "lora=none",
    ))
    if job.get("vae_tileshare"):
        if abi == 2:
            options.append("quant=vae-video-dec=int8:tile")
        else:
            # The quant option also assigns a preset filename. The explicit selection must win.
            options.insert(0, "quant=vae-video-dec=int8")
            print("[tela:perf:warn] VAE TileShare is unavailable in ABI 4. Using the standard INT8 decoder.",
                  file=sys.stderr, flush=True)
    if job.get("force_single_pass"):
        options.append(f"window-frames={job['frames']}")
    if job.get("spark") is not None:
        options.append(f"spark={job['spark']}")
    for key in ("first_frame", "last_frame"):
        if job.get(key):
            options.append(f"{key.replace('_', '-')}={job[key]}")
    options.extend(f"lora={spec}" for spec in job["loras"])
    return options


WINDOWS_PATH_OPTIONS = {
    "checkpoint", "text-encoder", "video-vae", "video-vae-decode", "audio-vae",
    "tokenizer", "first-frame", "last-frame", "lora",
}


def encode_native_option(option: str) -> bytes:
    key, _, value = option.partition("=")
    if os.name != "nt" or key not in WINDOWS_PATH_OPTIONS:
        return option.encode("utf-8")

    # Tela constructs Windows filesystem paths from narrow strings.
    try:
        encoded = value.encode("mbcs")
        if encoded.decode("mbcs") == value:
            return key.encode("ascii") + b"=" + encoded
    except UnicodeError:
        pass
    raise ValueError(f"Tela's Windows DLL cannot represent the {key} path in the current ANSI code page: {value}")


def native_error(message: bytes) -> str:
    try:
        return message.decode("utf-8")
    except UnicodeDecodeError:
        return message.decode("mbcs" if os.name == "nt" else "utf-8", errors="replace")


def library_abi(library):
    library.h3_abi_version.restype = c.c_uint32
    return library.h3_abi_version()


def bind(library):
    abi = library_abi(library)
    if abi not in SUPPORTED_H3_ABIS:
        raise RuntimeError(f"Unsupported Tela H3 ABI {abi}. Supported H3 ABIs: 2 and 4.")
    input_type = InputsV4 if abi == 4 else Inputs
    structures = [("h3_picture_bytes", Picture), ("h3_inputs_bytes", input_type), ("h3_outputs_bytes", Outputs)]
    if abi == 4:
        structures += [("h3_video_bytes", GuideVideo), ("h3_output_spec_bytes", OutputSpec)]
        library.h3_get_output_spec.argtypes = [c.c_void_p, c.POINTER(OutputSpec)]
        library.h3_get_output_spec.restype = c.c_int
    for name, structure in structures:
        measure = getattr(library, name)
        measure.restype = c.c_size_t
        if measure() != c.sizeof(structure):
            raise RuntimeError(f"Tela ABI size mismatch for {structure.__name__}.")
    library.h3_open.argtypes = [c.POINTER(c.c_char_p), c.c_int]
    library.h3_open.restype = c.c_void_p
    library.h3_error.argtypes = [c.c_void_p]
    library.h3_error.restype = c.c_char_p
    library.h3_render.argtypes = [c.c_void_p, c.POINTER(input_type), c.POINTER(Outputs)]
    library.h3_render.restype = c.c_int
    library.h3_set_progress.argtypes = [c.c_void_p, c.c_void_p, c.c_void_p]
    library.h3_set_progress.restype = None
    library.h3_close.argtypes = [c.c_void_p]
    library.h3_close.restype = None
    return abi, input_type


def dll_search_path(path):
    return os.add_dll_directory(str(path.parent)) if os.name == "nt" else nullcontext()


def load_pcm(job, key):
    if job.get(key):
        import numpy as np

        return np.load(job[key], mmap_mode="r", allow_pickle=False), job[f"{key}_rate"]
    return None, 0


def populate_media(inputs, abi, guide, fps, guide_sound, guide_rate, sound, sound_rate):
    if guide is not None:
        frames, height, width = guide.shape[:3]
        if abi == 4:
            video = GuideVideo(guide.ctypes.data_as(RGB), frames, width, height, fps)
            if guide_sound is not None:
                video.audio = guide_sound.ctypes.data_as(PCM)
                video.audio_samples, video.audio_channels = guide_sound.shape
                video.audio_rate = guide_rate
            inputs.guides = (GuideVideo * 1)(video)
            inputs.guide_count = 1
        else:
            inputs.guide = guide.ctypes.data_as(RGB)
            inputs.guide_frames, inputs.guide_height, inputs.guide_width = frames, height, width
            inputs.guide_fps = fps
            if sound is None:
                sound, sound_rate = guide_sound, guide_rate
    if sound is not None:
        inputs.audio = sound.ctypes.data_as(PCM)
        inputs.audio_samples, inputs.audio_channels = sound.shape
        inputs.audio_rate = sound_rate


def render(job, output):
    import numpy as np
    from PIL import Image

    sampling = "single-pass" if job.get("force_single_pass") else "auto"
    print(f"render_settings sampling={sampling} frames={job['frames']} "
          f"size={job['width']}x{job['height']} budget={job['vram_budget']}", file=sys.stderr, flush=True)
    path = Path(job["library"]).resolve()
    with dll_search_path(path):
        library = c.CDLL(str(path))
        abi, input_type = bind(library)
        print(f"render_settings H3 ABI {abi} library={path}", file=sys.stderr, flush=True)
        options = generation_options(job, abi) if "sampler" in job else pika_options(job, abi)
        options = [encode_native_option(option) for option in options]
        native_options = (c.c_char_p * len(options))(*options)
        references = []
        for image_path in job["references"]:
            with Image.open(image_path) as image:
                references.append(np.array(image.convert("RGB")))
        pictures = (Picture * len(references))(*(
            Picture(img.ctypes.data_as(RGB), img.shape[1], img.shape[0], 0.0)
            for img in references
        ))
        inputs = input_type(
            prompt=job["prompt"].encode("utf-8"), width=job["width"], height=job["height"],
            frames=job["frames"], seed=job["seed"], sheets=pictures, sheet_count=len(pictures),
            cfg_scale=1.0,
        )
        guide = np.load(job["guide"], mmap_mode="r", allow_pickle=False) if job.get("guide") else None
        guide_sound, guide_rate = load_pcm(job, "guide_sound")
        sound, sound_rate = load_pcm(job, "sound")
        populate_media(inputs, abi, guide, job.get("guide_fps", 24), guide_sound, guide_rate, sound, sound_rate)
        engine = library.h3_open(native_options, len(options))
        if not engine:
            raise RuntimeError(native_error(library.h3_error(None)))
        callback_ref = None
        progress_path = Path(job["progress_file"]) if job.get("progress_file") else None
        if progress_path is not None:
            fallback_steps = max(1, len(job.get("knots", "1,0").split(",")) - 1)
            progress = RenderProgress(fallback_steps, Path(output).with_suffix(".log"), abi)
            last_pair = None

            def _on_progress(_ctx, event_ptr):
                nonlocal last_pair
                if not event_ptr:
                    return
                ev = event_ptr.contents
                pair = progress.update(ev.stage, ev.step, ev.steps, ev.block, ev.blocks)
                if pair is None or pair == last_pair:
                    return
                last_pair = pair
                value, total = pair
                try:
                    progress_path.write_text(json.dumps({"value": value, "max": total}), encoding="utf-8")
                except OSError:
                    pass

            callback_ref = PROGRESS_FN(_on_progress)
            library.h3_set_progress(engine, c.cast(callback_ref, c.c_void_p), None)
        try:
            if abi == 4:
                spec = OutputSpec()
                if library.h3_get_output_spec(engine, c.byref(spec)) or (spec.family, spec.latent_c, spec.fps) != (b"h3", 24, 24):
                    raise RuntimeError("Tela ABI 4 did not report the expected MiniMax H3 output spec.")
            result = Outputs()
            if library.h3_render(engine, c.byref(inputs), c.byref(result)):
                raise RuntimeError(native_error(library.h3_error(engine)))
            shape = video_shape(result.width, result.height, result.frame_count, result.latent_floats)
            silent_mode = job.get("audio_mode") == "none"
            if not result.latent or not result.frames or (not silent_mode and (not result.audio or result.audio_samples < 1)):
                raise RuntimeError("Tela produced an incomplete video latent, preview or audio.")
            latent = np.ctypeslib.as_array(result.latent, shape=(result.latent_floats,)).reshape(shape)
            if result.audio and result.audio_samples > 0:
                audio = np.ctypeslib.as_array(result.audio, shape=(result.audio_samples * 2,)).reshape(-1, 2)
                audio_rate = result.audio_rate
            else:
                steps = max(1, (result.frame_count * 5) // 3)
                audio = np.zeros((steps * 800, 2), dtype=np.float32)
                audio_rate = 32000
            data = dict(latent=latent, audio=audio, audio_rate=audio_rate)
            if job.get("preview", True):
                frames_shape = (result.frame_count, result.height, result.width, 3)
                data["frames"] = np.ctypeslib.as_array(result.frames, shape=(int(np.prod(frames_shape)),)).reshape(frames_shape)
            np.savez(output, **data)
        finally:
            if callback_ref is not None:
                library.h3_set_progress(engine, None, None)
            library.h3_close(engine)


if __name__ == "__main__":
    if sys.argv[1] in ("--abi", "--verify-abi"):
        path = Path(sys.argv[2]).resolve()
        with dll_search_path(path):
            library = c.CDLL(str(path))
            print(bind(library)[0] if sys.argv[1] == "--verify-abi" else library_abi(library))
    else:
        config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        render(config, sys.argv[2])
