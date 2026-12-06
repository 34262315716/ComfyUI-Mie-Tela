"""Read-only check for the installed Tela runtime and CUDA device."""

import asyncio
import json
import logging
from pathlib import Path
import sys
from threading import Event

from aiohttp import web
from comfy_api.latest import io
from server import PromptServer

from .backend import find_executable, probe_tela_runtime
from .install import REQUIRED_WINDOWS_FILES


logger = logging.getLogger(__name__)
_registered_servers: set[int] = set()

COMMON_RUNTIME_ASSETS = (
    "assets/qwen2-tokenizer/vocab.json",
    "assets/qwen2-tokenizer/merges.txt",
    "assets/h3-act-scales.safetensors",
)


def _verify_runtime_files(executable: Path, managed_root: Path) -> None:
    runtime = executable.parent.parent
    if sys.platform == "win32":
        if runtime.resolve() == managed_root.resolve():
            required = REQUIRED_WINDOWS_FILES
        else:
            if not executable.with_name("h3.dll").is_file():
                raise FileNotFoundError(f"h3.dll was not found beside {executable}.")
            required = COMMON_RUNTIME_ASSETS
        missing = [name for name in required if not (runtime / name).is_file()]
        if missing:
            raise FileNotFoundError("Missing runtime files: " + ", ".join(missing))
    else:
        if not (executable.parent / "libh3.so").is_file():
            raise FileNotFoundError(f"libh3.so was not found beside {executable}.")
        missing = [name for name in COMMON_RUNTIME_ASSETS if not (runtime / name).is_file()]
        if missing:
            raise FileNotFoundError("Missing runtime files: " + ", ".join(missing))


def check_runtime_status(on_progress=None):
    if on_progress:
        on_progress({"event": "progress", "phase": "runtime"})

    root = Path(__file__).resolve().parent
    release = json.loads((root / "runtime_release.json").read_text(encoding="utf-8"))
    managed_root = root / ".runtime" / f"tela-{release['version']}"
    try:
        executable = find_executable()
        _verify_runtime_files(executable, managed_root)
    except FileNotFoundError as error:
        result = {"runtime_ready": False, "status": str(error)}
        if sys.platform == "win32":
            result["download"] = {"official": release["url"], "archive": release["name"], "directory": str(root)}
        return result

    if on_progress:
        on_progress({"event": "progress", "phase": "cuda"})
    try:
        gpu = probe_tela_runtime(executable)
    except RuntimeError as error:
        return {"runtime_ready": False, "status": str(error)}

    summary = gpu.get("name") or "NVIDIA CUDA device"
    free = gpu.get("vram_free_mb")
    total = gpu.get("vram_total_mb")
    if isinstance(free, int) and isinstance(total, int) and total:
        summary += f" · {free / 1024:.1f} / {total / 1024:.1f} GiB VRAM free"
    lines = [f"Runtime ready: {executable}", summary, "H3 ABI 2 · CUDA initialized."]
    if gpu.get("support") == "untested":
        lines.append("Tela reports this GPU architecture as untested.")
    return {"runtime_ready": True, "summary": summary, "status": "\n".join(lines)}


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
        except InterruptedError:
            if not stopped.is_set():
                events.put_nowait({"event": "error", "status": "Runtime check was interrupted."})
        except Exception:
            logger.exception("Tela runtime check failed")
            events.put_nowait({"event": "error", "status": "Runtime check failed. See the ComfyUI server log."})
        else:
            logger.info("Tela runtime check completed (ready=%s)", result["runtime_ready"])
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


def register_routes(server_instance=None):
    instance = server_instance if server_instance is not None else getattr(PromptServer, "instance", None)
    if instance is None or getattr(instance, "routes", None) is None:
        return False
    key = id(instance)
    if key in _registered_servers:
        return False
    instance.routes.post("/mie/tela/check-runtime")(check_runtime_endpoint)
    _registered_servers.add(key)
    return True


register_routes()


class TelaCheckRuntime(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="MieTelaCheckRuntime",
            display_name="Tela Check Runtime 🐑",
            category="Mie/Tela",
            description="Check whether the installed Tela runtime can start and initialize CUDA.",
            is_output_node=True,
            outputs=[
                io.Boolean.Output("runtime_ready"),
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
        return io.NodeOutput(
            result["runtime_ready"],
            status,
            ui={"text": (status,), "tela_runtime": (result,)},
        )
