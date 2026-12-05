"""ComfyUI inputs and VIDEO output for the independent Tela runtime."""
from pathlib import Path
import tempfile

import folder_paths
from comfy import model_management
from comfy_api.latest import InputImpl, io
from PIL import Image

from .backend import Weights, find_executable, render_command, run_render


MISSING_CHECKPOINT = "(add a MiniMax H3 video checkpoint)"
ENCODER = "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
VIDEO_VAE = "minimax_h3_video_vae_int8_convrot.safetensors"
AUDIO_VAE = "minimax_h3_audio_vae_fp32.safetensors"


def find_weight(category: str, filename: str) -> Path:
    for candidate in folder_paths.get_filename_list(category):
        if Path(candidate).name.casefold() == filename.casefold():
            return Path(folder_paths.get_full_path_or_raise(category, candidate)).resolve()
    raise FileNotFoundError(f"Add {filename} to ComfyUI's {category} model paths.")


def checkpoint_names() -> list[str]:
    def is_h3_video(name):
        name = Path(name).name.lower()
        return (
            any(family in name for family in ("fl2va", "ref2va", "singularity"))
            and "hybrid" not in name
            and ("h3" in name or "singularity" in name)
            and name.endswith(".safetensors")
        )

    return [
        name for name in folder_paths.get_filename_list("diffusion_models")
        if is_h3_video(name)
    ] or [MISSING_CHECKPOINT]


def save_reference(tensor, path: Path) -> Path | None:
    if tensor is None:
        return None
    if len(tensor) != 1:
        raise ValueError("Tela reference inputs accept one image each.")
    pixels = (tensor[0].detach().cpu().clamp(0, 1) * 255).byte().numpy()
    Image.fromarray(pixels).save(path)
    return path


class TelaRender(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        checkpoints = checkpoint_names()
        loras = [
            name for name in folder_paths.get_filename_list("loras")
            if name.lower().endswith(".safetensors") and "h3" in name.lower()
        ]
        return io.Schema(
            node_id="MieTelaRender",
            display_name="Tela Render",
            category="Mie/Tela",
            description="Generate a MiniMax H3 video with the external Sfumato Tela runtime. Connect to Save Video.",
            not_idempotent=True,
            inputs=[
                io.Combo.Input("checkpoint", options=checkpoints),
                io.Combo.Input("mode", options=["FL2VA", "Ref2VA"]),
                io.String.Input("prompt", multiline=True),
                io.Int.Input("width", default=512, min=32, max=4096, step=32),
                io.Int.Input("height", default=320, min=32, max=4096, step=32),
                io.Int.Input("frames", default=124, min=5, max=14400, step=1,
                             tooltip="Use 17 × n + 5 frames, e.g. 73 or 124."),
                io.Int.Input("steps", default=8, min=1, max=100),
                io.Int.Input("seed", default=42, min=0, max=0xFFFFFFFFFFFFFFFF,
                             control_after_generate=True),
                io.Combo.Input("lora", options=["none", *loras]),
                io.Float.Input("lora_strength", default=1.0, min=0.0, max=2.0, step=0.05),
                io.Combo.Input("sampler", options=["euler", "lcm"]),
                io.Combo.Input("shift", options=["6/3", "12/3"]),
                io.Combo.Input("audio", options=["generate", "none"]),
                io.Combo.Input("vram_budget", options=["auto", "6gb", "8gb", "12gb", "16gb"]),
                io.Image.Input("reference_image", optional=True,
                               tooltip="FL2VA opening frame or Ref2VA reference image."),
                io.Image.Input("last_frame", optional=True, tooltip="FL2VA closing frame."),
            ],
            outputs=[io.Video.Output("video")],
        )

    @classmethod
    def execute(
        cls, checkpoint, mode, prompt, width, height, frames, steps, seed, lora,
        lora_strength, sampler, shift, audio, vram_budget,
        reference_image=None, last_frame=None,
    ) -> io.NodeOutput:
        if checkpoint == MISSING_CHECKPOINT:
            raise ValueError(MISSING_CHECKPOINT)
        if not prompt.strip():
            raise ValueError("Enter a video prompt.")
        executable = find_executable()
        weights = Weights(
            checkpoint=Path(folder_paths.get_full_path_or_raise("diffusion_models", checkpoint)).resolve(),
            text_encoder=find_weight("text_encoders", ENCODER),
            video_vae=find_weight("vae", VIDEO_VAE),
            audio_vae=find_weight("vae", AUDIO_VAE),
            lora=None if lora == "none" else Path(folder_paths.get_full_path_or_raise("loras", lora)).resolve(),
        )
        work = Path(tempfile.mkdtemp(prefix="mie-tela-", dir=folder_paths.get_temp_directory()))
        output = work / "tela.mp4"
        prompt_file = work / "prompt.txt"
        prompt_file.write_text(prompt, encoding="utf-8")
        command = render_command(
            executable=executable, weights=weights, prompt_file=prompt_file, output=output,
            mode=mode, width=width, height=height, frames=frames, steps=steps, seed=seed,
            sampler=sampler, shift=shift, lora_strength=lora_strength, audio=audio, vram_budget=vram_budget,
            reference_image=save_reference(reference_image, work / "reference.png"),
            last_frame=save_reference(last_frame, work / "last.png"),
        )
        model_management.throw_exception_if_processing_interrupted()
        model_management.unload_all_models()
        model_management.soft_empty_cache()
        run_render(command, output, model_management.throw_exception_if_processing_interrupted)
        return io.NodeOutput(InputImpl.VideoFromFile(output))
