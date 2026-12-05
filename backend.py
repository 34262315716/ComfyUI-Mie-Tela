"""Build and execute an isolated Tela CLI render."""
from dataclasses import dataclass
from pathlib import Path
import json
import os
import shutil
import subprocess


@dataclass(frozen=True)
class Weights:
    checkpoint: Path
    text_encoder: Path
    video_vae: Path
    audio_vae: Path
    lora: Path | None = None


def find_executable() -> Path:
    configured = os.environ.get("TELA_EXECUTABLE")
    if configured:
        executable = Path(configured).expanduser().resolve()
        if not executable.is_file():
            raise FileNotFoundError(f"TELA_EXECUTABLE points to a missing file: {executable}")
        return executable

    name = "tela.exe" if os.name == "nt" else "tela"
    root = Path(__file__).resolve().parent
    if os.name == "nt":
        release = json.loads((root / "runtime_release.json").read_text(encoding="utf-8"))
        managed = root / ".runtime" / f"tela-{release['version']}" / "bin" / name
        if managed.is_file():
            return managed

    local = root / ".runtime" / "tela" / "bin" / name
    if local.is_file():
        return local

    on_path = shutil.which(name)
    if on_path:
        return Path(on_path).resolve()
    raise FileNotFoundError("Tela was not found. Run this plugin's install.py on Windows x64, or set TELA_EXECUTABLE.")


def render_command(
    *, executable, weights, prompt_file, output, mode, width, height, frames,
    steps, seed, sampler, shift, lora_strength, audio, vram_budget,
    reference_image=None, last_frame=None,
) -> list[str]:
    if width <= 0 or height <= 0 or width % 32 or height % 32:
        raise ValueError("Width and height must be positive multiples of 32.")
    if frames < 5 or (frames - 5) % 17:
        raise ValueError("H3 video frames must be 17 × n + 5, for example 73 or 124.")
    if mode == "Ref2VA" and last_frame is not None:
        raise ValueError("The last frame input is available only with FL2VA.")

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
    if weights.lora is not None:
        command.extend(["--lora", f"{weights.lora}:{lora_strength:g}:branch"])
    if reference_image is not None:
        flag = "--first-frame" if mode == "FL2VA" else "--ref"
        command.extend([flag, str(reference_image)])
    if last_frame is not None:
        command.extend(["--last-frame", str(last_frame)])
    return command


def run_render(command, output: Path, check_interrupted) -> None:
    for executable in ("ffmpeg", "ffprobe"):
        if shutil.which(executable) is None:
            raise FileNotFoundError(f"{executable} is missing from the ComfyUI process PATH.")
    run_output_process(command, output, check_interrupted, "an MP4")


def run_output_process(command, output: Path, check_interrupted, description: str) -> None:
    log_path = output.with_suffix(".log")
    check_interrupted()
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            while process.poll() is None:
                check_interrupted()
                try:
                    process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    if process.returncode or not output.is_file() or not output.stat().st_size:
        with log_path.open("rb") as log:
            log.seek(max(0, log_path.stat().st_size - 8192))
            tail = log.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Tela did not produce {description} (exit {process.returncode}). Log: {log_path}\n{tail}")
