import importlib.util
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))
from _comfy_stubs import PACKAGE_NAME, install_comfy_stubs, load_plugin_module

install_comfy_stubs()
if "aiohttp" not in sys.modules:
    aiohttp = types.ModuleType("aiohttp")
    aiohttp.web = types.SimpleNamespace(StreamResponse=Mock)
    sys.modules["aiohttp"] = aiohttp


class RuntimeNodeTest(unittest.TestCase):
    def test_imports_cleanly_when_prompt_server_instance_is_none(self):
        runtime_node = load_plugin_module("runtime_node")
        self.assertTrue(hasattr(runtime_node, "TelaCheckRuntime"))

        spec = importlib.util.spec_from_file_location(PACKAGE_NAME, ROOT / "__init__.py")
        init_mod = importlib.util.module_from_spec(spec)
        init_mod.__path__ = [str(ROOT)]
        sys.modules[PACKAGE_NAME] = init_mod
        spec.loader.exec_module(init_mod)
        coro = init_mod.comfy_entrypoint()
        try:
            coro.send(None)
        except StopIteration as done:
            ext = done.value
        coro2 = ext.get_node_list()
        try:
            coro2.send(None)
        except StopIteration as done2:
            nodes = done2.value
        self.assertEqual(len(nodes), 8)

    def test_register_routes_is_idempotent(self):
        runtime_node = load_plugin_module("runtime_node")
        post = Mock(side_effect=lambda _path: (lambda fn: fn))
        fake_server = types.SimpleNamespace(routes=types.SimpleNamespace(post=post))
        runtime_node.register_routes(fake_server)
        runtime_node.register_routes(fake_server)
        post.assert_called_once_with("/mie/tela/check-runtime")

    def test_linux_runtime_check_requires_bundled_tokenizer(self):
        runtime_node = load_plugin_module("runtime_node")
        with tempfile.TemporaryDirectory() as folder:
            bin_dir = pathlib.Path(folder) / "bin"
            bin_dir.mkdir(parents=True)
            exe = bin_dir / "tela"
            exe.write_bytes(b"elf")
            lib_dir = bin_dir.parent / "lib"
            lib_dir.mkdir()
            (lib_dir / "libh3.so").write_bytes(b"so")
            with patch.object(runtime_node, "find_executable", return_value=exe), \
                 patch.object(runtime_node.sys, "platform", "linux"):
                result = runtime_node.check_runtime_status()
                self.assertFalse(result["runtime_ready"])
                self.assertIn("vocab.json", result["status"])

    def test_custom_windows_executable_allows_system_cuda_dlls(self):
        runtime_node = load_plugin_module("runtime_node")
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            for rel in (
                "bin/tela.exe",
                "bin/h3.dll",
                "bin/tela.dll",
                "assets/qwen2-tokenizer/vocab.json",
                "assets/qwen2-tokenizer/merges.txt",
                "assets/h3-act-scales.safetensors",
            ):
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"ok")
            exe = root / "bin" / "tela.exe"
            with patch.dict(os.environ, {"TELA_EXECUTABLE": str(exe)}), \
                 patch.object(runtime_node, "find_executable", return_value=exe), \
                 patch.object(runtime_node.sys, "platform", "win32"), \
                 patch.object(runtime_node, "probe_tela_runtime", return_value={"name": "RTX 5080"}):
                result = runtime_node.check_runtime_status()
                self.assertTrue(result["runtime_ready"])

    def test_execute_returns_structured_tela_runtime_ui_payload(self):
        runtime_node = load_plugin_module("runtime_node")
        sample = {"runtime_ready": True, "summary": "RTX 5080", "status": "Runtime ready"}
        with patch.object(runtime_node, "check_runtime_status", return_value=sample):
            output = runtime_node.TelaCheckRuntime.execute()
            self.assertEqual(output.args, (True, "Runtime ready"))
            self.assertEqual(output.ui["tela_runtime"], (sample,))
            self.assertEqual(output.ui["text"], ("Runtime ready",))


if __name__ == "__main__":
    unittest.main()
