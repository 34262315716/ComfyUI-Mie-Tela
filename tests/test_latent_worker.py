import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import latent_worker


class TelaLatentTest(unittest.TestCase):
    def test_73_frames_match_comfy_h3_video_latent(self):
        self.assertEqual(latent_worker.video_shape(480, 864, 73, 24 * 22 * 54 * 30), (24, 22, 54, 30))

    def test_inconsistent_dll_output_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "latent"):
            latent_worker.video_shape(480, 864, 73, 24 * 17 * 54 * 30)

    def test_pika_profile_uses_reference_schedule(self):
        job = dict(checkpoint="E:/ref.safetensors", text_encoder="E:/encoder.safetensors",
                   video_vae="F:/video.safetensors", audio_vae="F:/audio.safetensors",
                   lora="F:/pika.safetensors", tokenizer="F:/assets/tokenizer", vram_budget="12gb")
        options = latent_worker.pika_options(job)
        self.assertIn("sampler=lcm", options)
        self.assertIn("steps=6", options)
        self.assertIn("knots=1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0", options)
        self.assertIn("lora=F:/pika.safetensors:1.0:branch", options)


if __name__ == "__main__":
    unittest.main()
