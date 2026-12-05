import hashlib
import io
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import install


class RuntimeInstallTest(unittest.TestCase):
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

    def test_inspection_distinguishes_missing_invalid_and_verified_zip(self):
        data = self.bundle()
        release = self.release(data)
        with tempfile.TemporaryDirectory() as folder, patch.object(install, "urlopen") as request:
            plugin = pathlib.Path(folder)
            self.assertEqual(install.inspect_windows_zip(plugin, release), (None, False))
            backup = plugin / release["name"]
            backup.write_bytes(b"partial")
            self.assertEqual(install.inspect_windows_zip(plugin, release), (backup, False))
            backup.write_bytes(data)
            self.assertEqual(install.inspect_windows_zip(plugin, release), (backup, True))
            request.assert_not_called()

    def test_inspection_reports_bytes_read_while_hashing_the_backup(self):
        data = b"123456789"
        release = self.release(data)
        progress = []
        with tempfile.TemporaryDirectory() as folder:
            plugin = pathlib.Path(folder)
            backup = plugin / release["name"]
            backup.write_bytes(data)
            with patch.object(install, "CHUNK_SIZE", 2), patch.object(install, "PROGRESS_INTERVAL", 4):
                result = install.inspect_windows_zip(plugin, release, lambda read, total: progress.append((read, total)))
        self.assertEqual(result, (backup, True))
        self.assertEqual(progress, [(0, 9), (4, 9), (8, 9), (9, 9)])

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
