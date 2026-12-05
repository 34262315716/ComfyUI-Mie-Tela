"""Read-only check for the installed Windows runtime and backup ZIP."""

import json
from pathlib import Path
import sys

from comfy_api.latest import io, ui

from .backend import find_executable
from .install import REQUIRED_WINDOWS_FILES, inspect_windows_zip


class TelaCheckRuntime(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MieTelaCheckRuntime",
            display_name="Tela Check Runtime 🐑",
            category="Mie/Tela",
            description="Check the installed Windows runtime and verify any local backup ZIP.",
            is_output_node=True,
            outputs=[
                io.Boolean.Output("runtime_ready"),
                io.Boolean.Output("zip_verified"),
                io.String.Output("status"),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls):
        return float("nan")

    @classmethod
    def execute(cls):
        if sys.platform != "win32":
            status = "This check is for the Tela Windows x64 package."
            return io.NodeOutput(False, False, status, ui=ui.PreviewText(status))

        root = Path(__file__).resolve().parent
        release = json.loads((root / "runtime_release.json").read_text(encoding="utf-8"))
        lines = [f"Plugin package: Tela {release['version']} (Windows x64)"]
        ready = False
        try:
            executable = find_executable()
        except FileNotFoundError as error:
            lines.append(f"Runtime missing: {error}")
        else:
            runtime = executable.parent.parent
            missing = [name for name in REQUIRED_WINDOWS_FILES if not (runtime / name).is_file()]
            ready = not missing
            if ready:
                lines.append(f"Runtime ready: {executable}")
            else:
                lines.extend((f"Runtime incomplete: {runtime}", "Missing: " + ", ".join(missing)))

        archive, verified = inspect_windows_zip(root, release)
        if archive is None:
            lines.append(f"Backup ZIP not found: {root / release['name']}")
        elif verified:
            lines.append(f"Backup ZIP SHA-256 verified: {archive}")
        else:
            lines.append(f"Backup ZIP SHA-256 mismatch: {archive}")

        if not ready:
            lines.append("To prepare the runtime, run install.py with ComfyUI's Python.")
        status = "\n".join(lines)
        return io.NodeOutput(ready, verified, status, ui=ui.PreviewText(status))
