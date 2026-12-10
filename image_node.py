"""Tela image node — MiniMax-H3-Image still generation.

Renders a single still with the external Sfumato Tela runtime and returns it as a
native ComfyUI IMAGE tensor, so the result can feed any downstream image node.

The video samplers call `latent_worker.py` (a ctypes shim around h3.dll) and get a
.npz latent back. Stills are different: Tela's CLI writes a PNG directly when it is
given `--image-vae` and a `.png` output path, so this module drives `tela render`
through the same subprocess helpers the deprecated `TelaRender` node uses.
"""

from pathlib import Path

import numpy as np
import torch
from PIL import Image
from comfy import model_management
from comfy_api.latest import io
import folder_paths

from .backend import (
    MAX_REFERENCE_IMAGES,
    allocate_comfy_task_directory, find_executable, prepare_vram_for_subprocess,
    run_output_process, tela_subprocess_env, temporary_inputs,
)
from .nodes import TelaLoRAStack, ordered_reference_pictures, save_reference, TelaRuntimeNode  # noqa: F401  (TelaRuntimeNode re-exported for symmetry)


IMAGE_VAE = "minimax_h3_image_vae_fp16.safetensors"
MISSING_IMAGE_CHECKPOINT = "(add a MiniMax H3 Image checkpoint)"


def image_checkpoint_names() -> list[str]:
    """Checkpoints that can plausibly drive H3-Image.

    Tela loads whatever `--checkpoint` points at, so every diffusion_models entry is
    offered; the ones whose name mentions image are listed first for convenience.
    """
    names = folder_paths.get_filename_list("diffusion_models") or []
    if not names:
        return [MISSING_IMAGE_CHECKPOINT]
    preferred = [name for name in names if "image" in Path(name).name.lower()]
    rest = [name for name in names if name not in preferred]
    return preferred + rest


def image_vae_names() -> list[str]:
    names = folder_paths.get_filename_list("vae") or []
    preferred = [name for name in names if "image" in Path(name).name.lower()]
    rest = [name for name in names if name not in preferred]
    ordered = preferred + rest
    if IMAGE_VAE in ordered:
        ordered.remove(IMAGE_VAE)
        ordered.insert(0, IMAGE_VAE)
    return ["auto", *ordered] if ordered else ["auto", IMAGE_VAE]


def image_command(*, executable, checkpoint, text_encoder, image_vae, prompt_file, output,
                  width, height, steps, seed, sampler, vram_budget, extra_loras=(),
                  reference_images=()) -> list[str]:
    if width <= 0 or height <= 0 or width % 32 or height % 32:
        raise ValueError("Width and height must be positive multiples of 32.")
    command = [
        str(executable), "render",
        "--checkpoint", str(checkpoint),
        "--text-encoder", str(text_encoder),
        "--image-vae", (str(image_vae) if image_vae not in (None, "", "auto") else "auto"),
        "--prompt", f"@{prompt_file}",
        "--width", str(width), "--height", str(height),
        "--steps", str(steps), "--seed", str(seed), "--sampler", sampler,
        "--cfg", "1.0", "--audio", "none",
        "--vram-budget", vram_budget, "--preview", "off", "--lora", "none",
        "-o", str(output),
    ]
    for lora in extra_loras:
        command.extend(["--lora", lora.argument()])
    for picture in reference_images:
        command.extend(["--ref", str(picture)])
    return command


def load_still(path: Path) -> torch.Tensor:
    """Read a rendered PNG back as an IMAGE batch of one frame, [1, H, W, 3]."""
    with Image.open(path) as handle:
        rgb = handle.convert("RGB")
        pixels = np.asarray(rgb, dtype=np.float32) / 255.0
    return torch.from_numpy(pixels).unsqueeze(0)


class TelaImage(TelaRuntimeNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MieTelaImage",
            display_name="Tela Image 🐑",
            category="Mie/Tela",
            description=(
                "Generate a MiniMax-H3-Image still with the external Sfumato Tela runtime. "
                "Needs an H3-Image checkpoint and the 2D Image VAE; returns a ComfyUI IMAGE."
            ),
            not_idempotent=True,
            inputs=[
                io.Combo.Input("checkpoint", options=image_checkpoint_names(),
                               tooltip="MiniMax-H3-Image diffusion model."),
                io.Combo.Input("text_encoder", options=folder_paths.get_filename_list("text_encoders"),
                               tooltip="Qwen3-VL 32B text encoder."),
                io.Combo.Input("image_vae", options=image_vae_names(), default="auto",
                               tooltip="2D Image VAE. Required for H3-Image; the 3D video VAE is not a substitute."),
                io.String.Input("prompt", multiline=True),
                io.Int.Input("width", default=1024, min=32, max=8192, step=32, tooltip="Multiples of 32. 16 MP is 3552x4736."),
                io.Int.Input("height", default=1024, min=32, max=8192, step=32, tooltip="Multiples of 32. 16 MP is 3552x4736."),
                io.Int.Input("steps", default=6, min=1, max=100, tooltip="MiniMax-H3-Image defaults to a 6-step PDD schedule."),
                io.Int.Input("seed", default=42, min=0, max=0xFFFFFFFFFFFFFFFF,
                             control_after_generate=True),
                io.String.Input("sampler", default="euler",
                               tooltip="Any Tela sampler: lcm, euler, piflow, res_2s, euler_ancestral, res_multistep, dpmpp_2m, dpmpp_2m_sde, er_sde, dpmpp_3m_sde."),
                io.String.Input("vram_budget", default="8gb",
                               tooltip="auto, or a hard cap such as 6gb / 8gb / 12gb / 16gb / 7230mb, up to 1024 GiB."),
                io.Autogrow.Input("reference_images", optional=True,
                                  display_name="Reference Pictures",
                                  template=io.Autogrow.TemplatePrefix(
                                      input=io.Image.Input("reference_picture"),
                                      prefix="ref_image_", min=0, max=MAX_REFERENCE_IMAGES,
                                  ),
                                  tooltip="Pictures are numbered in socket order, up to nine. H3-Image uses them as <Picture N>."),
                TelaLoRAStack.Input("lora_stack", optional=True),
            ],
            outputs=[io.Image.Output("image")],
        )

    @classmethod
    def execute(cls, checkpoint, text_encoder, image_vae, prompt, width, height,
                steps, seed, sampler, vram_budget, lora_stack=None,
                reference_images=None) -> io.NodeOutput:
        if checkpoint == MISSING_IMAGE_CHECKPOINT:
            raise ValueError(MISSING_IMAGE_CHECKPOINT)
        if not prompt.strip():
            raise ValueError("Enter an image prompt.")
        executable = find_executable()
        checkpoint_path = Path(folder_paths.get_full_path_or_raise("diffusion_models", checkpoint)).resolve()
        encoder_path = Path(folder_paths.get_full_path_or_raise("text_encoders", text_encoder)).resolve()
        if image_vae == "auto":
            # Resolve locally so the run does not depend on TELA_MODELS being inherited.
            resolved = folder_paths.get_full_path("vae", IMAGE_VAE)
            vae_path = Path(resolved).resolve() if resolved else "auto"
        else:
            vae_path = Path(folder_paths.get_full_path_or_raise("vae", image_vae)).resolve()

        task = allocate_comfy_task_directory("mie-tela-image-")
        output = task / "tela.png"
        with temporary_inputs("inputs-", parent=task) as work:
            prompt_file = work / "prompt.txt"
            prompt_file.write_text(prompt, encoding="utf-8")
            pictures = [save_reference(image, work / (f"ref-{index}.png"))
                        for index, image in enumerate(ordered_reference_pictures(reference_images), start=1)]
            command = image_command(
                executable=executable,
                checkpoint=checkpoint_path,
                text_encoder=encoder_path,
                image_vae=vae_path,
                prompt_file=prompt_file.relative_to(task),
                output=Path(output.name),
                width=width, height=height, steps=steps, seed=seed,
                sampler=sampler, vram_budget=vram_budget,
                extra_loras=tuple(lora_stack or ()),
                reference_images=[picture.relative_to(task) for picture in pictures],
            )
            prepare_vram_for_subprocess(model_management)
            try:
                run_output_process(
                    command, output,
                    model_management.throw_exception_if_processing_interrupted,
                    "a rendered still",
                    env=tela_subprocess_env(executable), cwd=task,
                )
            except BaseException:
                output.unlink(missing_ok=True)
                raise
            image = load_still(output)
        output.unlink(missing_ok=True)
        return io.NodeOutput(image)
