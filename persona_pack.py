"""Tela refmod persona packs for Ref2VA generation with locked frames.

Tela does not combine first/last frames with reference pictures. With frame locks, the frames become pinned reference
pictures and the character pictures go in as a persona pack built with ``tela refmod``. Packs are cached by picture content.
"""
import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from .backend import find_executable, tela_subprocess_env

PACK_ENCODER_VAE = "minimax_h3_video_vae_fp16.safetensors"


def refmod_directory():
    root = os.environ.get("TELA_MODELS")
    return (Path(root) if root else Path.home() / ".tela" / "models") / "refmods"


def picture_digest(pictures):
    digest = hashlib.sha1()
    for picture in pictures:
        digest.update(str(tuple(picture.shape)).encode())
        digest.update(picture[0].detach().cpu().numpy().astype(np.float16).tobytes())
    return digest.hexdigest()[:16]


def named_pack(name):
    path = Path(name)
    if not path.suffix:
        path = refmod_directory() / f"{name}.safetensors"
    if not path.is_file():
        raise FileNotFoundError(f"Persona pack not found: {path}")
    return path


def models_root():
    import folder_paths

    vae = folder_paths.get_full_path("vae", PACK_ENCODER_VAE)
    if vae is None:
        raise FileNotFoundError(f"Building a persona pack needs {PACK_ENCODER_VAE} in ComfyUI's vae folder.")
    return Path(vae).resolve().parent.parent


def persona_pack(pictures, name="", *, run=subprocess.run):
    """Return a refmod path: an existing pack by name or path, or one built from the pictures and cached."""
    if name.strip():
        return named_pack(name.strip())
    if not pictures:
        raise ValueError("Locking a frame in Ref2VA generation needs reference pictures or a persona pack.")
    path = refmod_directory() / f"pictures_{picture_digest(pictures)}.safetensors"
    if path.is_file():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    executable = find_executable()
    with tempfile.TemporaryDirectory(prefix="mie-tela-refmod-") as work:
        command = [str(executable), "refmod"]
        for index, picture in enumerate(pictures):
            file = Path(work) / f"picture_{index}.png"
            array = (picture[0].detach().clamp(0, 1).cpu().numpy() * 255).round().astype(np.uint8)
            Image.fromarray(array[..., :3]).save(file)
            command += ["--ref", str(file)]
        command += ["--models", str(models_root()), "-o", str(path)]
        result = run(command, env=tela_subprocess_env(executable), capture_output=True, text=True)
    if result.returncode or not path.is_file():
        raise RuntimeError(f"Tela could not build a persona pack (exit {result.returncode}): {(result.stderr or result.stdout)[-1500:]}")
    return path
