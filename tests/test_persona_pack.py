import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import torch

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))
from _comfy_stubs import load_plugin_module

persona_pack = load_plugin_module("persona_pack")


class PersonaPackTest(unittest.TestCase):
    def test_builds_once_per_set_of_pictures_and_reuses_the_cache(self):
        pictures = [torch.full((1, 8, 8, 3), 0.2), torch.full((1, 8, 8, 3), 0.6)]
        calls = []

        def run(command, **kwargs):
            calls.append(command)
            pathlib.Path(command[command.index("-o") + 1]).write_bytes(b"pack")
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as root, \
                patch.dict(os.environ, {"TELA_MODELS": root}), \
                patch.object(persona_pack, "find_executable", return_value=pathlib.Path("tela.exe")), \
                patch.object(persona_pack, "tela_subprocess_env", return_value={}), \
                patch.object(persona_pack, "models_root", return_value=pathlib.Path("F:/models")):
            first = persona_pack.persona_pack(pictures, run=run)
            again = persona_pack.persona_pack(pictures, run=run)
            other = persona_pack.persona_pack(pictures[:1], run=run)
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)
        self.assertEqual(len(calls), 2)
        command = calls[0]
        self.assertEqual(command[:2], ["tela.exe", "refmod"])
        self.assertEqual(command.count("--ref"), 2)
        self.assertEqual(command[command.index("--models") + 1], str(pathlib.Path("F:/models")))
        self.assertEqual(first.parent, pathlib.Path(root) / "refmods")

    def test_named_pack_and_missing_inputs(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"TELA_MODELS": root}):
            (pathlib.Path(root) / "refmods").mkdir()
            (pathlib.Path(root) / "refmods" / "hero.safetensors").write_bytes(b"pack")
            self.assertEqual(persona_pack.persona_pack([], "hero"), pathlib.Path(root) / "refmods" / "hero.safetensors")
            with self.assertRaises(FileNotFoundError):
                persona_pack.persona_pack([], "missing")
            with self.assertRaisesRegex(ValueError, "reference pictures or a persona pack"):
                persona_pack.persona_pack([])


if __name__ == "__main__":
    unittest.main()
