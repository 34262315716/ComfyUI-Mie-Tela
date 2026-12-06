import hashlib
import io
import json
import pathlib
import runpy
import shutil
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import install


class RuntimeInstallTest(unittest.TestCase):
    def linux_bundle(self, *extras):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            for name in install.REQUIRED_LINUX_FILES:
                entry = tarfile.TarInfo(name)
                entry.mode = 0o755 if name == "bin/tela" else 0o644
                entry.size = 7
                archive.addfile(entry, io.BytesIO(b"fixture"))
            for extra in extras:
                archive.addfile(extra)
        return data.getvalue()

    def test_linux_startup_extracts_official_layout_offline(self):
        data = self.linux_bundle()
        with tempfile.TemporaryDirectory() as folder, patch("urllib.request.urlopen") as request:
            plugin = pathlib.Path(folder)
            linux = {**self.release(data), "name": "tela-linux-x86_64.tar.gz", "directory": "tela-v0.4.8-linux-x86_64"}
            script = self.startup_script(plugin, {**self.release(b"windows"), "linux": linux})
            (plugin / linux["name"]).write_bytes(data)
            with patch.object(sys, "platform", "linux"), patch("platform.machine", return_value="x86_64"):
                runpy.run_path(str(script))
            root = plugin / ".runtime" / linux["directory"]
            self.assertTrue((root / "bin/tela").is_file())
            self.assertTrue((root / "lib/libh3.so").is_file())
            if sys.platform != "win32":
                self.assertTrue((root / "bin/tela").stat().st_mode & 0o111)
            request.assert_not_called()

    def test_linux_tar_rejects_paths_outside_runtime(self):
        entry = tarfile.TarInfo("../outside")
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            archive = root / "tela-linux-x86_64.tar.gz"
            archive.write_bytes(self.linux_bundle(entry))
            with self.assertRaisesRegex(RuntimeError, "Invalid Tela archive entry"):
                install.extract_archive(archive, root / "runtime")
            self.assertFalse((root / "outside").exists())

    @unittest.skipUnless(sys.platform == "linux", "requires real Linux symlinks")
    def test_linux_tar_extracts_relative_symlink_chains_out_of_order(self):
        links = []
        for name, destination in (
            ("bin/tela-library.so", "../lib/libtela.so"),
            ("lib/libtela.so", "libtela.so.2"),
            ("lib/libtela.so.2", "libh3.so"),
        ):
            entry = tarfile.TarInfo(name)
            entry.type, entry.linkname = tarfile.SYMTYPE, destination
            links.append(entry)
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            archive = root / "tela-linux-x86_64.tar.gz"
            archive.write_bytes(self.linux_bundle(*links))
            target = root / "runtime"
            install.extract_archive(archive, target)
            link = target / links[0].name
            self.assertEqual(link.readlink().as_posix(), links[0].linkname)
            self.assertEqual(link.read_bytes(), b"fixture")

    def test_linux_tar_rejects_outside_and_circular_symlinks(self):
        for destination in ("../../outside.so", "libalias.so"):
            with self.subTest(destination=destination), tempfile.TemporaryDirectory() as folder:
                root = pathlib.Path(folder)
                entry = tarfile.TarInfo("lib/libalias.so")
                entry.type, entry.linkname = tarfile.SYMTYPE, destination
                archive = root / "tela-linux-x86_64.tar.gz"
                archive.write_bytes(self.linux_bundle(entry))
                target = root / "runtime"
                with self.assertRaisesRegex(RuntimeError, "Invalid Tela archive entry"):
                    install.extract_archive(archive, target)
                self.assertFalse((target / entry.name).is_symlink())

    def bundle(self, extra=None):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for file in install.REQUIRED_WINDOWS_FILES:
                archive.writestr(file, "fixture")
            if extra:
                archive.writestr(extra, "outside")
        return data.getvalue()

    def release(self, data):
        return dict(version="v0.4.8", name="tela-windows-x86_64.zip",
                    url="https://example.test/tela.zip", sha256=hashlib.sha256(data).hexdigest())

    def startup_script(self, plugin, release):
        source = pathlib.Path(install.__file__).parent
        for name in ("install.py", "prestartup_script.py"):
            shutil.copyfile(source / name, plugin / name)
        (plugin / "runtime_release.json").write_text(json.dumps(release), encoding="utf-8")
        return plugin / "prestartup_script.py"

    def test_startup_installs_plugin_root_backup_without_network(self):
        data = self.bundle()
        with tempfile.TemporaryDirectory() as folder, patch("urllib.request.urlopen") as request:
            plugin = pathlib.Path(folder)
            release = self.release(data)
            script = self.startup_script(plugin, release)
            archive = plugin / release["name"]
            archive.write_bytes(data)
            with patch.object(sys, "platform", "win32"), patch("platform.machine", return_value="AMD64"):
                runpy.run_path(str(script))
            target = plugin / ".runtime" / ("tela-" + release["version"])
            self.assertTrue(install.is_complete(target))
            self.assertEqual(archive.read_bytes(), data)
            request.assert_not_called()

    def test_startup_without_backup_leaves_online_install_to_manager(self):
        with tempfile.TemporaryDirectory() as folder, patch("urllib.request.urlopen") as request:
            plugin = pathlib.Path(folder)
            script = self.startup_script(plugin, self.release(self.bundle()))
            with patch.object(sys, "platform", "win32"), patch("platform.machine", return_value="AMD64"):
                runpy.run_path(str(script))
            self.assertFalse((plugin / ".runtime").exists())
            request.assert_not_called()

    def test_startup_reports_bad_backup_and_continues(self):
        with tempfile.TemporaryDirectory() as folder, patch("urllib.request.urlopen") as request:
            plugin = pathlib.Path(folder)
            release = self.release(self.bundle())
            script = self.startup_script(plugin, release)
            (plugin / release["name"]).write_bytes(b"incomplete ZIP")
            message = io.StringIO()
            with patch.object(sys, "platform", "win32"), patch("platform.machine", return_value="AMD64"), redirect_stderr(message):
                runpy.run_path(str(script))
            self.assertIn("SHA-256", message.getvalue())
            self.assertIn("restart ComfyUI", message.getvalue())
            request.assert_not_called()

    def test_fresh_install_downloads_and_repeat_reuses(self):
        data = self.bundle()
        with tempfile.TemporaryDirectory() as folder, patch.object(install, "urlopen", return_value=io.BytesIO(data)) as request:
            path = pathlib.Path(folder)
            release = self.release(data)
            target = install.install_runtime(path, release)
            self.assertTrue((target / "bin" / "h3.dll").is_file())
            self.assertEqual(install.install_runtime(path, release), target)
            request.assert_called_once()

    def test_verified_cached_archive_is_reused_offline(self):
        data = self.bundle()
        with tempfile.TemporaryDirectory() as folder, patch.object(install, "urlopen") as request:
            path = pathlib.Path(folder)
            release = self.release(data)
            (path / release["name"]).write_bytes(data)
            self.assertTrue(install.install_runtime(path, release).is_dir())
            request.assert_not_called()

    def test_plugin_root_zip_is_preferred_even_with_an_abandoned_partial_download(self):
        data = self.bundle()
        with tempfile.TemporaryDirectory() as folder, patch.object(install, "urlopen") as request:
            plugin = pathlib.Path(folder)
            release = self.release(data)
            offline = plugin / release["name"]
            offline.write_bytes(data)
            runtime = plugin / ".runtime"
            abandoned = runtime / "install-abandoned" / release["name"]
            abandoned.parent.mkdir(parents=True)
            abandoned.write_bytes(b"incomplete download")
            target = install.install_runtime(runtime, release, offline_archive=offline)
            self.assertTrue((target / "bin" / "tela.exe").is_file())
            self.assertTrue(abandoned.is_file())
            request.assert_not_called()

    def test_invalid_plugin_root_zip_reports_checksum_without_starting_download(self):
        data = self.bundle()
        with tempfile.TemporaryDirectory() as folder, patch.object(install, "urlopen") as request:
            plugin = pathlib.Path(folder)
            release = self.release(data)
            offline = plugin / release["name"]
            offline.write_bytes(b"wrong version or incomplete")
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                install.install_runtime(plugin / ".runtime", release, offline_archive=offline)
            request.assert_not_called()

    def test_checksum_failure_leaves_no_runtime(self):
        data = self.bundle()
        with tempfile.TemporaryDirectory() as folder, patch.object(install, "urlopen", return_value=io.BytesIO(b"corrupt")):
            path = pathlib.Path(folder)
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                install.install_runtime(path, self.release(data))
            self.assertEqual(list(path.iterdir()), [])

    def test_unsafe_member_is_rejected_before_install(self):
        data = self.bundle("../outside.exe")
        with tempfile.TemporaryDirectory() as folder, patch.object(install, "urlopen", return_value=io.BytesIO(data)):
            path = pathlib.Path(folder)
            with self.assertRaisesRegex(RuntimeError, "archive entry"):
                install.install_runtime(path, self.release(data))
            self.assertEqual(list(path.iterdir()), [])

    def test_incomplete_existing_destination_is_replaced_cleanly(self):
        data = self.bundle()
        with tempfile.TemporaryDirectory() as folder, patch.object(install, "urlopen", return_value=io.BytesIO(data)):
            path = pathlib.Path(folder)
            release = self.release(data)
            broken = path / f"tela-{release['version']}" / "bin"
            broken.mkdir(parents=True)
            (broken / "orphan.dll").write_bytes(b"leftover")
            target = install.install_runtime(path, release)
            self.assertTrue(install.is_complete(target))
            self.assertFalse((target / "bin" / "orphan.dll").exists())

    def test_downloaded_archive_is_cached_after_successful_verification(self):
        data = self.bundle()
        with tempfile.TemporaryDirectory() as folder, patch.object(install, "urlopen", return_value=io.BytesIO(data)):
            path = pathlib.Path(folder)
            release = self.release(data)
            install.install_runtime(path, release)
            self.assertTrue((path / release["name"]).is_file())


if __name__ == "__main__":
    unittest.main()
