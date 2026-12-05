"""A Pika Ref2VA render that can feed the native H3 latent upscaler."""

import json
import os
from pathlib import Path
import sys
import tempfile

import folder_paths
import numpy as np
import torch
from comfy import model_management
from comfy_api.latest import io

from .backend import find_executable, run_output_process
from .nodes import AUDIO_VAE, ENCODER, MISSING_CHECKPOINT, VIDEO_VAE, checkpoint_names, find_weight, save_reference


PIKA_REF2VA = "pika_h3_flex_ref2va_v1_bf16.safetensors"


class TelaPikaLatent(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        checkpoints = [n for n in checkpoint_names() if "ref2va" in n.lower() or "singularity" in n.lower()]
        return io.Schema(
            node_id="MieTelaPikaLatent",
            display_name="Tela Pika Latent (Ref2VA)",
            category="Mie/Tela",
            description="Render with the six-step Pika Ref2VA schedule and return the native H3 video latent and original audio.",
            inputs=[
                io.Combo.Input("checkpoint", options=checkpoints or [MISSING_CHECKPOINT]),
                io.String.Input("prompt", multiline=True),
                io.Int.Input("width", default=480, min=32, max=4096, step=32),
                io.Int.Input("height", default=864, min=32, max=4096, step=32),
                io.Int.Input("frames", default=73, min=5, max=14400),
                io.Int.Input("seed", default=66, min=0, max=0xFFFFFFFFFFFFFFFF,
                             control_after_generate=True),
                io.Combo.Input("vram_budget", options=["auto", "6gb", "8gb", "12gb", "16gb"]),
                io.Image.Input("reference_image"),
                io.Image.Input("reference_image_2", optional=True),
            ],
            outputs=[io.Latent.Output("video_latent"), io.Audio.Output("audio"), io.Image.Output("preview_frames")],
        )

    @classmethod
    def execute(cls, checkpoint, prompt, width, height, frames, seed, vram_budget,
                reference_image, reference_image_2=None):
        if checkpoint == MISSING_CHECKPOINT or not prompt.strip():
            raise ValueError("Select a Ref2VA checkpoint and enter a prompt.")
        if width % 32 or height % 32 or frames < 5 or (frames - 5) % 17:
            raise ValueError("Use dimensions divisible by 32 and 17 × n + 5 frames.")

        executable = find_executable()
        library = executable.with_name("h3.dll" if os.name == "nt" else "libh3.so")
        tokenizer = executable.parent.parent / "assets" / "qwen2-tokenizer"
        if not library.is_file() or not (tokenizer / "vocab.json").is_file():
            raise FileNotFoundError("Tela Pika Latent requires h3.dll (libh3.so on Linux) and the bundled tokenizer.")

        work = Path(tempfile.mkdtemp(prefix="mie-tela-latent-", dir=folder_paths.get_temp_directory()))
        references = [
            save_reference(image, work / f"reference-{index}.png")
            for index, image in enumerate((reference_image, reference_image_2), start=1) if image is not None
        ]
        config = work / "render.json"
        config.write_text(json.dumps({
            "library": str(library),
            "tokenizer": str(tokenizer),
            "checkpoint": str(Path(folder_paths.get_full_path_or_raise("diffusion_models", checkpoint)).resolve()),
            "text_encoder": str(find_weight("text_encoders", ENCODER)),
            "video_vae": str(find_weight("vae", VIDEO_VAE)),
            "audio_vae": str(find_weight("vae", AUDIO_VAE)),
            "lora": str(find_weight("loras", PIKA_REF2VA)),
            "references": [str(path) for path in references],
            "prompt": prompt, "width": width, "height": height, "frames": frames,
            "seed": seed, "vram_budget": vram_budget,
        }), encoding="utf-8")
        output = work / "tela.npz"
        worker = Path(__file__).resolve().with_name("latent_worker.py")
        model_management.throw_exception_if_processing_interrupted()
        model_management.unload_all_models()
        model_management.soft_empty_cache()
        run_output_process(
            [sys.executable, str(worker), str(config), str(output)],
            output, model_management.throw_exception_if_processing_interrupted, "a native H3 latent",
        )
        with np.load(output, allow_pickle=False) as data:
            latent = {"samples": torch.from_numpy(data["latent"]).unsqueeze(0)}
            audio = {
                "waveform": torch.from_numpy(data["audio"]).transpose(0, 1).unsqueeze(0).contiguous(),
                "sample_rate": int(data["audio_rate"]),
            }
            preview = torch.from_numpy(data["frames"]).float().div_(255)
        output.unlink()
        return io.NodeOutput(latent, audio, preview)
