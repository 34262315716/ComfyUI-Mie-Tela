import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))
from _comfy_stubs import load_plugin_module

persona_pack = load_plugin_module("persona_pack")


class PersonaPackTest(unittest.TestCase):
    def test_named_pack_uses_the_tela_refmods_directory(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"TELA_MODELS": root}):
            pack = pathlib.Path(root) / "refmods" / "hero.safetensors"
            pack.parent.mkdir()
            pack.touch()
            for name in ("hero", "hero.safetensors", str(pack)):
                with self.subTest(name=name):
                    self.assertEqual(persona_pack.named_pack(name), pack.resolve())
            with self.assertRaises(FileNotFoundError):
                persona_pack.named_pack("missing")


if __name__ == "__main__":
    unittest.main()
