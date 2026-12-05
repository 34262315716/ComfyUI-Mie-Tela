import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import backend


class RenderCommandTest(unittest.TestCase):
    def command(self, **changes):
        parameters = dict(
            executable=pathlib.Path("C:/Runtime With Spaces/tela.exe"),
            weights=backend.Weights(
                checkpoint=pathlib.Path("E:/H3/fl2va.safetensors"),
                text_encoder=pathlib.Path("E:/H3/encoder.safetensors"),
                video_vae=pathlib.Path("F:/H3/video.safetensors"),
                audio_vae=pathlib.Path("F:/H3/audio.safetensors"),
                lora=pathlib.Path("F:/H3/turbo.safetensors"),
            ),
            prompt_file=pathlib.Path("F:/Some Job/prompt.txt"),
            output=pathlib.Path("F:/Some Job/take.mp4"),
            mode="FL2VA", width=512, height=320, frames=73, steps=8, seed=42,
            sampler="euler", shift="6/3", lora_strength=1.0, audio="generate",
            vram_budget="12gb", reference_image=pathlib.Path("F:/Some Job/first.png"),
            last_frame=pathlib.Path("F:/Some Job/last.png"),
        )
        parameters.update(changes)
        return backend.render_command(**parameters)

    def test_fl2va_preserves_absolute_paths_without_a_shell(self):
        command = self.command()
        self.assertEqual(command[:2], [str(pathlib.Path("C:/Runtime With Spaces/tela.exe")), "render"])
        for flag, path in [("--checkpoint", "E:/H3/fl2va.safetensors"),
                           ("--text-encoder", "E:/H3/encoder.safetensors"),
                           ("--video-vae", "F:/H3/video.safetensors"),
                           ("--video-vae-decode", "F:/H3/video.safetensors"),
                           ("--audio-vae", "F:/H3/audio.safetensors"),
                           ("--first-frame", "F:/Some Job/first.png"),
                           ("--last-frame", "F:/Some Job/last.png")]:
            self.assertEqual(command[command.index(flag) + 1], str(pathlib.Path(path)))
        self.assertNotIn("--ref", command)
        self.assertIn("@" + str(pathlib.Path("F:/Some Job/prompt.txt")), command)
        self.assertIn(str(pathlib.Path("F:/H3/turbo.safetensors")) + ":1:branch", command)

    def test_ref2va_passes_reference_image_and_rejects_last_frame(self):
        command = self.command(mode="Ref2VA", last_frame=None)
        self.assertEqual(command[command.index("--ref") + 1], str(pathlib.Path("F:/Some Job/first.png")))
        self.assertNotIn("--first-frame", command)
        with self.assertRaisesRegex(ValueError, "last frame"):
            self.command(mode="Ref2VA")

    def test_invalid_frame_count_or_dimensions_fail_before_launch(self):
        with self.assertRaisesRegex(ValueError, "17"):
            self.command(frames=72)
        with self.assertRaisesRegex(ValueError, "32"):
            self.command(width=513)


if __name__ == "__main__":
    unittest.main()
