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
        job["extra_loras"] = [{"path": "F:/identity.safetensors", "strength": 0.4, "mode": "branch"}]
        options = latent_worker.pika_options(job)
        self.assertIn("sampler=lcm", options)
        self.assertIn("steps=6", options)
        self.assertIn("knots=1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0", options)
        self.assertEqual(options[-2:], ["lora=F:/pika.safetensors:1.0:branch",
                                       "lora=F:/identity.safetensors:0.4:branch"])

    def test_generation_accepts_zero_or_ordered_weighted_loras(self):
        job = dict(checkpoint="E:/h3.safetensors", text_encoder="E:/encoder.safetensors",
                   video_vae="F:/video.safetensors", audio_vae="F:/audio.safetensors",
                   tokenizer="F:/assets/tokenizer", vram_budget="12gb", sampler="euler", knots="1,0")
        self.assertEqual(latent_worker.generation_options(dict(job, loras=[]))[-1], "lora=none")
        specs = ["F:/identity.safetensors:0.4:branch", "F:/style.safetensors:0.7:fold"]
        options = latent_worker.generation_options(dict(job, loras=specs))
        self.assertEqual(options[-3:], ["lora=none", *(f"lora={spec}" for spec in specs)])

    def test_generation_preserves_forced_audio_and_video_shift(self):
        job = dict(checkpoint="E:/h3.safetensors", text_encoder="E:/encoder.safetensors",
                   video_vae="F:/video.safetensors", audio_vae="F:/audio.safetensors",
                   tokenizer="F:/assets/tokenizer", vram_budget="12gb", sampler="euler", knots="1,0",
                   loras=[], shift="6/3", audio_mode="forced")
        self.assertIn("shift=6/3", latent_worker.generation_options(job))
        self.assertIn("audio=forced", latent_worker.generation_options(job))

    def test_progress_units_monotonically_advance_across_stages(self):
        enc = latent_worker.progress_units(0, 0, 6, 0, 50, 6)
        mid = latent_worker.progress_units(3, 2, 6, 25, 50, 6)
        step_done = latent_worker.progress_units(4, 2, 6, 50, 50, 6)
        done = latent_worker.progress_units(7, 6, 6, 50, 50, 6)
        self.assertEqual(enc[1], done[1])
        self.assertLess(enc[0], mid[0])
        self.assertLess(mid[0], step_done[0])
        self.assertEqual(done[0], done[1])

    def test_tileshare_is_opt_in_for_native_video_decode(self):
        job = dict(checkpoint="E:/h3.safetensors", text_encoder="E:/encoder.safetensors",
                   video_vae="F:/video.safetensors", audio_vae="F:/audio.safetensors",
                   tokenizer="F:/assets/tokenizer", vram_budget="auto", sampler="euler",
                   knots="1,0", loras=[])
        option = "quant=vae-video-dec=int8:tile"
        default = latent_worker.generation_options(job)
        self.assertNotIn(option, default)
        self.assertEqual(latent_worker.generation_options(dict(job, vae_tileshare=False)), default)
        enabled = latent_worker.generation_options(dict(job, vae_tileshare=True))
        self.assertEqual(enabled.count(option), 1)
        self.assertEqual([argument for argument in enabled if argument != option], default)


if __name__ == "__main__":
    unittest.main()
