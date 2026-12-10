"""Resolve an existing Tela RefMod selected for Ref2VA generation."""
import os
from pathlib import Path


def named_pack(name):
    path = Path(name).expanduser()
    if not path.is_file() and not path.is_absolute() and path.parent == Path("."):
        root = os.environ.get("TELA_MODELS")
        refmods = (Path(root) if root else Path.home() / ".tela" / "models") / "refmods"
        path = refmods / (path.name if path.suffix else f"{path.name}.safetensors")
    if not path.is_file():
        raise FileNotFoundError(f"Persona pack not found: {path}")
    return path.resolve()
