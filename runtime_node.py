"""Read-only check for the installed Windows runtime and backup ZIP."""

import asyncio
import json
import logging
from pathlib import Path
import sys
from threading import Event

from aiohttp import web
from comfy_api.latest import io, ui
from server import PromptServer

from .backend import find_executable
from .install import REQUIRED_WINDOWS_FILES, inspect_windows_zip


logger = logging.getLogger(__name__)
BACKUP_URL = "https://pan.quark.cn/s/bdd6b7526ce2"


def check_runtime_status(on_progress=None):
    if on_progress:
        on_progress({"event": "progress", "phase": "runtime"})
    if sys.platform != "win32":
        return {"runtime_ready": False, "zip_verified": False,
                "backup_state": "unavailable",
                "status": "This check is for the Tela Windows x64 package."}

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

    def report_zip(read, total):
        on_progress({"event": "progress", "phase": "zip", "read": read, "total": total})

    archive, verified = inspect_windows_zip(root, release, report_zip if on_progress else None)
    if archive is None:
        backup_state = "missing"
        lines.append(f"Backup ZIP not found: {root / release['name']}")
    elif verified:
        backup_state = "verified"
        lines.append(f"Backup ZIP SHA-256 verified: {archive}")
    else:
        backup_state = "mismatch"
        lines.append(f"Backup ZIP SHA-256 mismatch: {archive}")

    if not ready:
        lines.append("To prepare the runtime, run install.py with ComfyUI's Python.")
    result = {"runtime_ready": ready, "zip_verified": verified, "backup_state": backup_state,
              "version": release["version"], "status": "\n".join(lines)}
    if not ready:
        result["download"] = {"official": release["url"], "backup": BACKUP_URL,
                              "archive": release["name"], "directory": str(root)}
    return result


@PromptServer.instance.routes.post("/mie/tela/check-runtime")
async def check_runtime_endpoint(request):
    response = web.StreamResponse(headers={
        "Content-Type": "application/x-ndjson",
        "Cache-Control": "no-store",
        "X-Accel-Buffering": "no",
    })
    await response.prepare(request)
    loop = asyncio.get_running_loop()
    events = asyncio.Queue()
    stopped = Event()
    logger.info("Tela runtime check started")

    def report(event):
        if stopped.is_set():
            raise InterruptedError("The runtime check request ended.")
        loop.call_soon_threadsafe(events.put_nowait, event)

    async def inspect():
        try:
            result = await asyncio.to_thread(check_runtime_status, report)
        except Exception:
            logger.exception("Tela runtime check failed")
            events.put_nowait({"event": "error", "status": "Runtime check failed. See the ComfyUI server log."})
        else:
            logger.info("Tela runtime check completed (ready=%s, zip_verified=%s)",
                        result["runtime_ready"], result["zip_verified"])
            events.put_nowait({"event": "result", **result})

    worker = asyncio.create_task(inspect())
    try:
        while True:
            try:
                event = await asyncio.wait_for(events.get(), timeout=30)
            except asyncio.TimeoutError:
                logger.warning("Tela runtime check stopped reporting progress")
                event = {"event": "error", "status": "Runtime check reported no progress for 30 seconds."}
            await response.write((json.dumps(event) + "\n").encode("utf-8"))
            if event["event"] != "progress":
                break
    except ConnectionResetError:
        logger.info("Tela runtime check client disconnected")
    finally:
        stopped.set()
        worker.cancel()
    return response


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
        result = check_runtime_status()
        status = result["status"]
        return io.NodeOutput(result["runtime_ready"], result["zip_verified"], status, ui=ui.PreviewText(status))
