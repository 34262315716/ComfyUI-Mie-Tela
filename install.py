"""ComfyUI Manager post-install hook for the pinned official Tela runtime."""

import hashlib
import json
import platform
from pathlib import Path, PurePosixPath
import posixpath
import shutil
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen
import zipfile


REQUIRED_COMMON_FILES = (
    "assets/qwen2-tokenizer/vocab.json",
    "assets/qwen2-tokenizer/merges.txt",
    "assets/h3-act-scales.safetensors",
    "presets/default.txt",
)
REQUIRED_WINDOWS_FILES = (
    "bin/tela.exe",
    "bin/h3.dll",
    "bin/tela.dll",
    "bin/cublasLt64_12.dll",
    "bin/cudart64_12.dll",
    *REQUIRED_COMMON_FILES,
)
REQUIRED_LINUX_FILES = ("bin/tela", "lib/libh3.so", *REQUIRED_COMMON_FILES)

CHUNK_SIZE = 4 * 1024 * 1024
PROGRESS_INTERVAL = 64 * 1024 * 1024


def load_runtime_release(root):
    if sys.platform not in {"win32", "linux"} or platform.machine().lower() not in {"amd64", "x86_64"}:
        return None
    release = json.loads((root / "runtime_release.json").read_text(encoding="utf-8"))
    if sys.platform == "linux":
        return {"version": release["version"], **release["linux"]}
    return release


def runtime_directory(runtime_root, release):
    return runtime_root / release.get("directory", f"tela-{release['version']}")


def is_complete(directory, required=REQUIRED_WINDOWS_FILES):
    return all((directory / name).is_file() for name in required)


def matches_checksum(path, expected):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest() == expected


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


def validate_archive_path(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or chr(92) in name or ":" in name:
        raise RuntimeError(f"Invalid Tela archive entry: {name}")


def extract_tar_links(members, destination):
    pending = {}
    for entry in members:
        if not entry.issym():
            continue
        link = entry.linkname
        if not link or posixpath.isabs(link) or chr(92) in link or ":" in link:
            raise RuntimeError(f"Invalid Tela archive entry: {entry.name}")
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(entry.name), link))
        validate_archive_path(resolved)
        pending[entry.name] = (link, destination / resolved)

    while pending:
        ready = [name for name, (_, target) in pending.items() if target.is_file()]
        if not ready:
            raise RuntimeError(f"Invalid Tela archive entry: {next(iter(pending))} has a missing or circular link")
        for name in ready:
            link, _ = pending.pop(name)
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(link)


def extract_archive(archive, destination):
    if archive.name.endswith(".tar.gz"):
        with tarfile.open(archive, "r:gz") as source:
            members = source.getmembers()
            for entry in members:
                validate_archive_path(entry.name)
                if not (entry.issym() or entry.isfile() or entry.isdir()):
                    raise RuntimeError(f"Invalid Tela archive entry: {entry.name}")
            for entry in members:
                if entry.issym():
                    continue
                target = destination / entry.name
                if entry.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with source.extractfile(entry) as incoming, target.open("wb") as outgoing:
                        shutil.copyfileobj(incoming, outgoing)
                    target.chmod(0o755 if entry.mode & 0o111 else 0o644)
            extract_tar_links(members, destination)
        return
    with zipfile.ZipFile(archive) as source:
        for entry in source.infolist():
            name = entry.filename
            validate_archive_path(name)
            mode = entry.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise RuntimeError(f"Invalid Tela archive entry: {name}")
        source.extractall(destination)


def install_runtime(runtime_root, release, *, offline_archive=None, offline_only=False):
    runtime_root.mkdir(parents=True, exist_ok=True)
    destination = runtime_directory(runtime_root, release)
    linux = release["name"].endswith(".tar.gz")
    required = REQUIRED_LINUX_FILES if linux else REQUIRED_WINDOWS_FILES
    archive_type = "tar.gz" if linux else "ZIP"
    if is_complete(destination, required):
        print(f"[Mie-Tela] Runtime already prepared: {destination}", flush=True)
        return destination

    with TemporaryDirectory(prefix="install-", dir=runtime_root) as scratch:
        work = Path(scratch)
        cached = runtime_root / release["name"]
        downloaded = False
        if offline_archive is not None and offline_archive.is_file():
            archive = offline_archive
            if not matches_checksum(archive, release["sha256"]):
                raise RuntimeError(f"Backup {archive_type} failed the SHA-256 check for Tela {release['version']}: {archive}")
            print(f"[Mie-Tela] Using verified backup {archive_type}: {archive}", flush=True)
        elif offline_only:
            return None
        elif cached.is_file() and matches_checksum(cached, release["sha256"]):
            archive = cached
            print(f"[Mie-Tela] Using verified cached archive: {archive}", flush=True)
        else:
            archive = work / release["name"]
            download_archive(release["url"], archive)
            if not matches_checksum(archive, release["sha256"]):
                raise RuntimeError("Tela archive SHA-256 does not match the official release.")
            downloaded = True

        staged = work / "runtime"
        print("[Mie-Tela] SHA-256 verified. Extracting Tela runtime.", flush=True)
        extract_archive(archive, staged)
        if not is_complete(staged, required):
            raise RuntimeError(f"The verified Tela {archive_type} is missing required runtime or tokenizer files.")

        if downloaded:
            archive.replace(cached)

        if destination.exists() and not is_complete(destination, required):
            if destination.is_dir() and not destination.is_symlink():
                shutil.rmtree(destination)
            else:
                destination.unlink()

        try:
            staged.rename(destination)
        except OSError:
            if not is_complete(destination, required):
                raise
        print(f"[Mie-Tela] Runtime ready: {destination}", flush=True)
        return destination


def main(*, offline_only=False):
    root = Path(__file__).resolve().parent
    release = load_runtime_release(root)
    if release is None:
        if not offline_only:
            print("[Mie-Tela] Automatic runtime setup is available on Windows and Linux x86_64.")
        return 0

    offline_archive = root / release["name"]
    runtime_root = root / ".runtime"
    if offline_only:
        required = REQUIRED_LINUX_FILES if sys.platform == "linux" else REQUIRED_WINDOWS_FILES
        if not offline_archive.is_file() or is_complete(runtime_directory(runtime_root, release), required):
            return 0
    try:
        install_runtime(runtime_root, release, offline_archive=offline_archive, offline_only=offline_only)
    except Exception as error:
        print(f"[Mie-Tela] Runtime setup failed: {error}", file=sys.stderr, flush=True)
        print(
            f"[Mie-Tela] To install offline, place the complete Tela {release['version']} archive at {offline_archive} "
            "and restart ComfyUI.",
            file=sys.stderr,
            flush=True,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
