"""A shared ComfyUI interface for Tela H3 generation and refinement."""
from pathlib import Path

import comfy.sd
import comfy.utils
import folder_paths
import torch
from comfy_api.latest import io

from .backend import validate_reference_inputs
from .latent_node import generate_latent
from .nodes import (
    AUDIO_VAE, ENCODER, MISSING_CHECKPOINT, TelaLoRAStack, checkpoint_names,
    find_weight, ordered_reference_pictures, ref2va_inputs,
)
from .refine_node import refine_latent
from .refine_request import sampling_profile, split_latents, video_geometry


CONDITION_VIDEO_VAE = "minimax_h3_video_vae_fp16.safetensors"


def load_vae(filename):
    path = str(find_weight("vae", filename))
    weights, metadata = comfy.utils.load_torch_file(path, return_metadata=True)
    vae = comfy.sd.VAE(sd=weights, metadata=metadata)
    vae.throw_exception_if_invalid()
    return vae


def video_at_24fps(components):
    frames = components.images
    fps = float(components.frame_rate)
    if fps == 24:
        return frames
    indices = torch.arange(max(1, round(len(frames) * 24 / fps)), device=frames.device)
    return frames[(indices * (fps / 24)).long().clamp(max=len(frames) - 1)]


def encode_conditions(mode, geometry, prompt, first, last, pictures, guide, sound):
    from comfy_extras.nodes_minimax_h3 import MiniMaxH3ImageToVideo, MiniMaxH3ReferenceToVideo

    clip = comfy.sd.load_clip(
        ckpt_paths=[str(find_weight("text_encoders", ENCODER))],
        embedding_directory=folder_paths.get_folder_paths("embeddings"),
        clip_type=comfy.sd.CLIPType.MINIMAX,
    )
    width, height, frames = geometry
    if mode == "FL2VA":
        vae = load_vae(CONDITION_VIDEO_VAE) if first is not None or last is not None else None
        return MiniMaxH3ImageToVideo.execute(clip, vae, prompt, width, height, frames, first, last).args[0]

    components = guide.get_components() if guide is not None else None
    soundtrack = components.audio if components is not None and sound is None else None
    vae = load_vae(CONDITION_VIDEO_VAE) if pictures or components is not None else None
    audio_vae = load_vae(AUDIO_VAE) if sound is not None or soundtrack is not None else None
    return MiniMaxH3ReferenceToVideo.execute(
        clip, prompt, width, height, frames, vae=vae, audio_vae=audio_vae,
        ref_images={f"ref_image_{i}": img for i, img in enumerate(pictures)},
        ref_videos={"ref_video_0": video_at_24fps(components)} if components is not None else None,
        ref_video_audios={"ref_video_audio_0": soundtrack} if soundtrack is not None else None,
        ref_audios={"ref_audio_0": sound} if sound is not None else None,
    ).args[0]


def checkpoint_matches(checkpoint, model_type):
    families = ("ref2va", "singularity") if model_type == "Ref2VA" else ("fl2va",)
    return any(family in Path(checkpoint).name.lower() for family in families)


def sampler_schema(node_id, display_name, model_type=None):
    checkpoints = checkpoint_names()
    mode_inputs = []
    if model_type is not None:
        checkpoints = [name for name in checkpoints if checkpoint_matches(name, model_type)]
        mode_inputs.append(io.Float.Input("video_shift", default=12.0, min=1.0, max=24.0, step=0.1,
                                         tooltip="Video flow shift. The audio shift is 3."))
    else:
        mode_inputs.append(io.Combo.Input("model_type", options=["Ref2VA", "FL2VA"]))

    if model_type == "FL2VA":
        media = [io.Image.Input("first_frame", optional=True, display_name="First Frame"),
                 io.Image.Input("last_frame", optional=True, display_name="Last Frame")]
    elif model_type == "Ref2VA":
        media = [*ref2va_inputs(), io.Combo.Input("audio_mode", options=["generate", "forced"],
                    tooltip="For empty-latent generation. Forced audio uses the connected reference audio or guide soundtrack.")]
    else:
        media = [io.Image.Input("reference_image", optional=True, display_name="First Frame / Picture 1"),
                 io.Image.Input("last_frame", optional=True, display_name="Last Frame (FL2VA)"),
                 *ref2va_inputs()]

    return io.Schema(
        node_id=node_id,
        display_name=display_name,
        category="Mie/Tela",
        is_deprecated=model_type is None,
        description="Use an empty H3 latent to generate or a populated H3 latent to refine. Connect an optional stack of independently weighted Tela LoRAs.",
        inputs=[
            io.Latent.Input("samples", display_name="H3 Latent"),
            io.Combo.Input("start_from", options=["empty latent", "input latent"]),
            *mode_inputs,
            io.Combo.Input("checkpoint", options=checkpoints or [MISSING_CHECKPOINT]),
            io.String.Input("prompt", multiline=True),
            io.Combo.Input("sampler", options=["euler", "lcm", "pika_6"]),
            io.Int.Input("steps", default=6, min=1, max=100,
                         tooltip="Euler or LCM steps. The pika_6 preset has a fixed six-step schedule."),
            io.Float.Input("denoise", default=1.0, min=0.0, max=1.0, step=0.01),
            io.Int.Input("seed", default=66, min=0, max=0xFFFFFFFFFFFFFFFF, control_after_generate=True),
            io.Combo.Input("vram_budget", options=["auto", "6gb", "8gb", "12gb", "16gb"]),
            TelaLoRAStack.Input("lora_stack", optional=True, tooltip="Connect zero or more chained Tela Add LoRA nodes."),
            *media,
            io.Audio.Input("source_audio", optional=True, display_name="Keep Audio",
                           tooltip="Audio carried through an input-latent pass, separate from reference audio."),
        ],
        outputs=[io.Latent.Output("video_latent"), io.Audio.Output("audio")],
    )


class TelaFL2VASampler(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return sampler_schema("MieTelaFL2VASampler", "Tela FL2VA Sampler 🐑", "FL2VA")

    @classmethod
    def execute(cls, first_frame=None, **inputs):
        return sample_h3(model_type="FL2VA", reference_image=first_frame, **inputs)


class TelaRef2VASampler(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return sampler_schema("MieTelaRef2VASampler", "Tela Ref2VA Sampler 🐑", "Ref2VA")

    @classmethod
    def execute(cls, **inputs):
        return sample_h3(model_type="Ref2VA", **inputs)


class TelaH3Sampler(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return sampler_schema("MieTelaH3Sampler", "Tela H3 Sampler 🐑")

    @classmethod
    def execute(cls, **inputs):
        return sample_h3(**inputs)


def sample_h3(samples, start_from, model_type, checkpoint, prompt, sampler, steps, denoise, seed,
              vram_budget, lora_stack=None, reference_image=None, last_frame=None, reference_images=None,
              reference_video=None, reference_audio=None, source_audio=None, video_shift=12.0, audio_mode="generate"):
    video, audio_latent = split_latents(samples)
    geometry = video_geometry(video)
    if denoise == 0:
        return io.NodeOutput({"samples": video}, source_audio)

    if not checkpoint_matches(checkpoint, model_type):
        raise ValueError(f"Select a checkpoint that matches {model_type}.")
    if not prompt.strip():
        raise ValueError("Enter a prompt for the Tela H3 sampler.")
    extra = ordered_reference_pictures(reference_images)
    validate_reference_inputs(model_type, primary_picture=reference_image is not None,
                              extra_picture_count=len(extra), guide=reference_video is not None,
                              audio=reference_audio is not None)
    if last_frame is not None and model_type != "FL2VA":
        raise ValueError("The last frame socket is for FL2VA. Use Reference Pictures in Ref2VA.")

    first = reference_image if model_type == "FL2VA" else None
    pictures = [image for image in (reference_image, *extra) if image is not None] if model_type == "Ref2VA" else []
    sampler, sigmas = sampling_profile(sampler, steps, denoise, video_shift)
    loras = lora_stack or ()
    if start_from == "empty latent":
        if torch.count_nonzero(video) or (audio_latent is not None and torch.count_nonzero(audio_latent)):
            raise ValueError("This H3 latent contains samples. Set start_from to input latent.")
        knots = ",".join(format(sigma, ".8g") for sigma in sigmas.tolist())
        latent, audio, _ = generate_latent(
            checkpoint, prompt, geometry, seed, vram_budget, sampler, knots, loras,
            pictures, reference_video, reference_audio, first, last_frame, video_shift=video_shift, audio_mode=audio_mode,
        )
        return io.NodeOutput(latent, audio)

    from comfy_extras.nodes_audio import VAEEncodeAudio, vae_decode_audio

    positive = encode_conditions(model_type, geometry, prompt, first, last_frame, pictures,
                                 reference_video, reference_audio)
    if source_audio is not None:
        audio_latent = VAEEncodeAudio.execute(load_vae(AUDIO_VAE), source_audio).args[0]["samples"]
    elif audio_latent is not None and audio_latent.shape[-1]:
        source_audio = vae_decode_audio(load_vae(AUDIO_VAE), {"samples": audio_latent})
    refined = refine_latent(video, audio_latent, positive, checkpoint, loras, sampler, sigmas, seed, vram_budget, video_shift)
    return io.NodeOutput(refined, source_audio)
