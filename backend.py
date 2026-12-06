"""Build and execute an isolated Tela CLI render."""
from dataclasses import dataclass
from pathlib import Path
import gc
import json
import logging
import math
import os
import shutil
import signal
import subprocess
import sys

from .install import load_runtime_release, runtime_directory


logger = logging.getLogger(__name__)

H3_FPS = 24
MAX_REFERENCE_IMAGES = 9
MIN_GUIDE_FRAMES = 5
TELA_SUMMARY_PREFIXES = (
    "render_settings ", "context_window ", "context_window_prompts ",
    "dit_load ", "dit_stream ", "stages ", "decode video_vae:", "render ·", "[tela:perf]",
)


def validate_guide_frames(frame_count: int) -> None:
    if frame_count < MIN_GUIDE_FRAMES:
        raise ValueError(f"The Tela reference video needs at least {MIN_GUIDE_FRAMES} frames at {H3_FPS} fps.")


def reference_frame_indices(frame_count: int, source_fps: float) -> list[int]:
    if frame_count < 1 or not math.isfinite(source_fps) or source_fps <= 0:
        raise ValueError("The Tela reference video needs frames and a positive frame rate.")
    output_count = max(1, round(frame_count * H3_FPS / source_fps))
    return [min(int(index * source_fps / H3_FPS), frame_count - 1) for index in range(output_count)]


def ensure_temp_root(directory: str | Path) -> Path:
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    return root


def prepare_vram_for_subprocess(model_management) -> None:
    model_management.throw_exception_if_processing_interrupted()
    gc.collect()
    model_management.unload_all_models()
    gc.collect()
    model_management.soft_empty_cache()


def make_comfy_progress_callback():
    try:
        from comfy_api.latest import ComfyAPISync
        api = ComfyAPISync()
    except Exception:
        return None

    def report(value: int, total: int) -> None:
        try:
            api.execution.set_progress(value, total)
        except Exception:
            pass

    return report


@dataclass(frozen=True)
class Weights:
    checkpoint: Path
    text_encoder: Path
    video_vae: Path
    audio_vae: Path
    lora: Path | None = None


@dataclass(frozen=True)
class LoRA:
    path: Path
    strength: float
    mode: str = "branch"

    def argument(self) -> str:
        return f"{self.path}:{self.strength:g}:{self.mode}"


def find_executable() -> Path:
    configured = os.environ.get("TELA_EXECUTABLE")
    if configured:
        executable = Path(configured).expanduser().resolve()
        if not executable.is_file():
            raise FileNotFoundError(f"TELA_EXECUTABLE points to a missing file: {executable}")
        return executable

    name = "tela.exe" if sys.platform == "win32" else "tela"
    root = Path(__file__).resolve().parent
    release = load_runtime_release(root)
    if release is not None:
        managed = runtime_directory(root / ".runtime", release) / "bin" / name
        if managed.is_file():
            return managed

    local = root / ".runtime" / "tela" / "bin" / name
    if local.is_file():
        return local

    on_path = shutil.which(name)
    if on_path:
        return Path(on_path).resolve()
    raise FileNotFoundError(
        "Tela was not found. Put the official Tela archive for your platform next to install.py "
        "and restart ComfyUI, or set TELA_EXECUTABLE to an installed runtime."
    )


def runtime_root(executable: Path) -> Path:
    adjacent = executable.parent
    if (adjacent / "assets").is_dir():
        return adjacent
    if adjacent.name.lower() != "bin" and executable.with_name("libh3.so").is_file():
        return adjacent
    return adjacent.parent


def find_h3_library(executable: Path) -> Path:
    if sys.platform == "win32":
        candidates = (executable.with_name("h3.dll"),)
    else:
        candidates = (
            runtime_root(executable) / "lib" / "libh3.so",
            executable.with_name("libh3.so"),
        )
    for path in candidates:
        if path.is_file():
            return path
    locations = ", ".join(map(str, candidates))
    raise FileNotFoundError(f"Tela's H3 library was not found. Checked: {locations}")


def tela_subprocess_env(executable: Path, *, library: Path | None = None):
    if sys.platform != "linux":
        return None
    if library is None:
        try:
            library = find_h3_library(executable)
        except FileNotFoundError:
            return None
    directory = str(library.parent)
    inherited = os.environ.get("LD_LIBRARY_PATH", "")
    paths = [item for item in inherited.split(":") if item and item != directory]
    return {**os.environ, "LD_LIBRARY_PATH": ":".join([directory, *paths])}


def probe_tela_runtime(executable: Path):
    try:
        result = subprocess.run(
            [str(executable), "doctor", "--json"],
            capture_output=True, encoding="utf-8", errors="replace", timeout=20,
            env=tela_subprocess_env(executable),
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Tela did not respond to the CUDA check within 20 seconds.") from error
    except OSError as error:
        raise RuntimeError(f"Could not start Tela: {error}") from error

    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        detail = result.stderr.strip() or f"exit code {result.returncode}"
        raise RuntimeError(f"Tela did not return a diagnostic report: {detail[:500]}") from error
    if not isinstance(report, dict) or report.get("abi_version") != 2:
        raise RuntimeError("This Tela runtime is incompatible. The plugin requires H3 ABI 2.")
    # The CLI's top-level status also requires its own model folder and FFmpeg.
    # ComfyUI locates weights and handles sampler input/output separately.
    gpu = report.get("gpu") or {}
    if not isinstance(gpu, dict) or gpu.get("ok") is not True:
        raise RuntimeError("Tela started, but it could not initialize an NVIDIA CUDA device.")
    return gpu


def validate_reference_inputs(mode, *, primary_picture, extra_picture_count, guide, audio):
    if mode != "Ref2VA" and (extra_picture_count or guide or audio):
        raise ValueError("Extra reference pictures, a guide video and reference audio require Ref2VA.")
    picture_count = int(primary_picture) + extra_picture_count
    if picture_count > MAX_REFERENCE_IMAGES:
        raise ValueError("Ref2VA takes at most nine reference pictures across all image inputs.")
    if audio and not (picture_count or guide):
        raise ValueError("Reference audio needs at least one picture or guide video.")


def sampler_generation_audio(keep_audio, reference_audio):
    if keep_audio is not None:
        return "forced", keep_audio
    return "generate", reference_audio


def render_command(
    *, executable, weights, prompt_file, output, mode, width, height, frames,
    steps, seed, sampler, shift, lora_strength, audio, vram_budget,
    reference_image=None, last_frame=None, reference_images=(),
    reference_video=None, reference_audio=None, extra_loras=(),
) -> list[str]:
    if width <= 0 or height <= 0 or width % 32 or height % 32:
        raise ValueError("Width and height must be positive multiples of 32.")
    if frames < 5 or (frames - 5) % 17:
        raise ValueError("H3 video frames must be 17 × n + 5, for example 73 or 124.")
    if mode == "Ref2VA" and last_frame is not None:
        raise ValueError("The last frame input is available only with FL2VA.")
    validate_reference_inputs(
        mode, primary_picture=reference_image is not None, extra_picture_count=len(reference_images),
        guide=reference_video is not None, audio=reference_audio is not None,
    )
    if audio == "forced" and reference_video is None and reference_audio is None:
        raise ValueError("Forced audio requires a reference audio clip or a guide video with sound.")

    command = [
        str(executable), "render",
        "--checkpoint", str(weights.checkpoint),
        "--text-encoder", str(weights.text_encoder),
        "--video-vae", str(weights.video_vae),
        "--video-vae-decode", str(weights.video_vae),
        "--audio-vae", str(weights.audio_vae),
        "--prompt", f"@{prompt_file}",
        "--width", str(width), "--height", str(height), "--frames", str(frames),
        "--steps", str(steps), "--seed", str(seed), "--sampler", sampler,
        "--shift", shift, "--cfg", "1.0", "--audio", audio,
        "--vram-budget", vram_budget, "--preview", "off", "--lora", "none",
        "-o", str(output),
    ]
    loras = (LoRA(weights.lora, lora_strength), *extra_loras) if weights.lora is not None else extra_loras
    for lora in loras:
        command.extend(["--lora", lora.argument()])
    if reference_image is not None:
        flag = "--first-frame" if mode == "FL2VA" else "--ref"
        command.extend([flag, str(reference_image)])
    for picture in reference_images:
        command.extend(["--ref", str(picture)])
    if reference_video is not None:
        command.extend(["--guide", str(reference_video)])
    if reference_audio is not None:
        command.extend(["--ref", str(reference_audio)])
    if last_frame is not None:
        command.extend(["--last-frame", str(last_frame)])
    return command


def run_render(command, output: Path, check_interrupted) -> None:
    for executable in ("ffmpeg", "ffprobe"):
        if shutil.which(executable) is None:
            raise FileNotFoundError(f"{executable} is missing from the ComfyUI process PATH.")
    run_output_process(command, output, check_interrupted, "an MP4",
                       env=tela_subprocess_env(Path(command[0])))


def _terminate_process_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW, check=False,
        )
    elif hasattr(os, "killpg"):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait()


def _read_progress(progress_file: Path | None, last_reported, on_progress):
    if progress_file is None or on_progress is None or not progress_file.is_file():
        return last_reported
    try:
        payload = json.loads(progress_file.read_text(encoding="utf-8"))
        current = (int(payload["value"]), int(payload["max"]))
    except (OSError, ValueError, KeyError, TypeError):
        return last_reported
    if current != last_reported and current[1] > 0:
        on_progress(*current)
        return current
    return last_reported


def run_output_process(
    command, output: Path, check_interrupted, description: str,
    *, progress_file: Path | None = None, on_progress=None, env=None,
) -> None:
    log_path = output.with_suffix(".log")
    check_interrupted()
    last_reported = None
    popen_kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            env=env, **popen_kwargs,
        )
        try:
            while process.poll() is None:
                check_interrupted()
                last_reported = _read_progress(progress_file, last_reported, on_progress)
                try:
                    process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    continue
            last_reported = _read_progress(progress_file, last_reported, on_progress)
        finally:
            if process.poll() is None:
                _terminate_process_tree(process)

    _emit_tela_summary(log_path)
    if process.returncode or not output.is_file() or not output.stat().st_size:
        with log_path.open("rb") as log:
            log.seek(max(0, log_path.stat().st_size - 8192))
            tail = log.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Tela did not produce {description} (exit {process.returncode}). Log: {log_path}\n{tail}")


def _emit_tela_summary(log_path: Path) -> None:
    try:
        with log_path.open(encoding="utf-8", errors="replace") as log:
            for raw_line in log:
                line = raw_line.strip()
                if line.startswith(("[tela:perf:warn]", "tela: context windowing enabled")):
                    logger.warning("[Mie-Tela] %s", line)
                elif line.startswith(TELA_SUMMARY_PREFIXES):
                    logger.info("[Mie-Tela] %s", line)
                elif line.startswith("window_step "):
                    logger.debug("[Mie-Tela] %s", line)
    except OSError:
        return
    logger.debug("[Mie-Tela] Process log retained at %s", log_path)
