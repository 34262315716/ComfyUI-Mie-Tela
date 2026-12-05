"""ComfyUI Manager post-install hook for the pinned official Windows runtime."""

import hashlib
import json
import platform
from pathlib import Path, PurePosixPath
import stat
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen
import zipfile


REQUIRED_WINDOWS_FILES = (
    "bin/tela.exe",
    "bin/h3.dll",
    "bin/tela.dll",
    "bin/cublasLt64_12.dll",
    "bin/cudart64_12.dll",
    "assets/qwen2-tokenizer/vocab.json",
    "assets/qwen2-tokenizer/merges.txt",
    "assets/h3-act-scales.safetensors",
    "presets/default.txt",
)

CHUNK_SIZE = 4 * 1024 * 1024
PROGRESS_INTERVAL = 64 * 1024 * 1024


def is_complete(directory):
    return all((directory / name).is_file() for name in REQUIRED_WINDOWS_FILES)


def matches_checksum(path, expected, on_progress=None):
    digest = hashlib.sha256()
    read = reported = 0
    with path.open("rb") as source:
        if on_progress:
            total = path.stat().st_size
            on_progress(0, total)
        while chunk := source.read(CHUNK_SIZE):
            digest.update(chunk)
            read += len(chunk)
            if on_progress and read - reported >= PROGRESS_INTERVAL:
                on_progress(read, total)
                reported = read
        if on_progress and read != reported:
            on_progress(read, total)
    return digest.hexdigest() == expected


def inspect_windows_zip(plugin_root, release, on_progress=None):
    for directory in (plugin_root, plugin_root / ".runtime"):
        archive = directory / release["name"]
        if archive.is_file():
            return archive, matches_checksum(archive, release["sha256"], on_progress)
    return None, False


def download_archive(url, path):
    print(f"[Mie-Tela] Downloading {url}", flush=True)
    with urlopen(url, timeout=60) as response, path.open("wb") as target:
        received = 0
        next_progress = PROGRESS_INTERVAL
        while chunk := response.read(CHUNK_SIZE):
            target.write(chunk)
            received += len(chunk)
            if received >= next_progress:
                print(f"[Mie-Tela] Downloaded {received // (1024 * 1024)} MiB", flush=True)
                next_progress += PROGRESS_INTERVAL


def extract_archive(archive, destination):
    with zipfile.ZipFile(archive) as source:
        for entry in source.infolist():
            name = entry.filename
            path = PurePosixPath(name)
            mode = entry.external_attr >> 16
            if path.is_absolute() or ".." in path.parts or chr(92) in name or ":" in name or stat.S_ISLNK(mode):
                raise RuntimeError(f"Invalid Tela archive entry: {name}")
        source.extractall(destination)


def install_runtime(runtime_root, release, *, offline_archive=None):
    runtime_root.mkdir(parents=True, exist_ok=True)
    destination = runtime_root / f"tela-{release['version']}"
    if is_complete(destination):
        print(f"[Mie-Tela] Runtime already prepared: {destination}", flush=True)
        return destination

    with TemporaryDirectory(prefix="install-", dir=runtime_root) as scratch:
        work = Path(scratch)
        cached = runtime_root / release["name"]
        if offline_archive is not None and offline_archive.is_file():
            archive = offline_archive
            if not matches_checksum(archive, release["sha256"]):
                raise RuntimeError(f"Backup ZIP failed the SHA-256 check for Tela {release['version']}: {archive}")
            print(f"[Mie-Tela] Using verified backup ZIP: {archive}", flush=True)
        elif cached.is_file() and matches_checksum(cached, release["sha256"]):
            archive = cached
            print(f"[Mie-Tela] Using verified cached archive: {archive}", flush=True)
        else:
            archive = work / release["name"]
            download_archive(release["url"], archive)
            if not matches_checksum(archive, release["sha256"]):
                raise RuntimeError("Tela archive SHA-256 does not match the official release.")

        staged = work / "runtime"
        print("[Mie-Tela] SHA-256 verified. Extracting Tela runtime.", flush=True)
        extract_archive(archive, staged)
        if not is_complete(staged):
            raise RuntimeError("The verified Tela ZIP is missing required runtime or tokenizer files.")

        try:
            staged.rename(destination)
        except OSError:
            if not is_complete(destination):
                raise
        print(f"[Mie-Tela] Runtime ready: {destination}", flush=True)
        return destination


def main():
    if sys.platform != "win32" or platform.machine().lower() not in {"amd64", "x86_64"}:
        print("[Mie-Tela] Automatic runtime setup is available on Windows x64.")
        return 0

    root = Path(__file__).resolve().parent
    release = json.loads((root / "runtime_release.json").read_text(encoding="utf-8"))
    offline_archive = root / release["name"]
    try:
        install_runtime(root / ".runtime", release, offline_archive=offline_archive)
    except Exception as error:
        print(f"[Mie-Tela] Runtime setup failed: {error}", file=sys.stderr, flush=True)
        print(
            f"[Mie-Tela] To install offline, place the complete Tela {release['version']} ZIP at {offline_archive} "
            "and run install.py again.",
            file=sys.stderr,
            flush=True,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
