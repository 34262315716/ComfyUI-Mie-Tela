import pathlib
import sys
import unittest

import torch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from latent_worker import generation_options
from refine_request import make_start, sampling_profile, simple_refine_sigmas, video_geometry

class TelaRefineRequestTest(unittest.TestCase):
    def test_simple_3_step_schedule_uses_tail_and_ends_at_zero(self):
        sigmas = simple_refine_sigmas(3, 0.2)
        expected = torch.tensor([12*0.2/(1+11*0.2), 12*0.134/(1+11*0.134), 12*0.067/(1+11*0.067), 0])
        torch.testing.assert_close(sigmas, expected)

    def test_start_is_seeded_noise_blended_into_draft(self):
        draft = torch.ones(24, 2, 4, 6)
        other_draft = torch.zeros_like(draft)
        start, noise = make_start(draft, 0.4, 17)
        start_other, noise_other = make_start(other_draft, 0.4, 17)
        torch.testing.assert_close(start, 0.6 * draft + 0.4 * noise)
        torch.testing.assert_close(noise, noise_other)
        torch.testing.assert_close(start - start_other, 0.6 * draft)

    def test_canvas_and_duration_come_from_the_h3_latent(self):
        self.assertEqual(video_geometry(torch.empty(1, 24, 22, 54, 30)), (480, 864, 73))

    def test_pika_schedule_always_has_six_steps(self):
        sampler, sigmas = sampling_profile("pika_6", 18, 1.0)
        self.assertEqual(sampler, "lcm")
        torch.testing.assert_close(sigmas, torch.tensor([1, 0.972973, 0.923077, 0.8, 0.571429, 0.333333, 0]))
        options = generation_options(dict(
            checkpoint="h3", text_encoder="text", video_vae="video", audio_vae="audio",
            tokenizer="tokenizer", vram_budget="auto", sampler=sampler, loras=[],
            knots=",".join(format(sigma, ".8g") for sigma in sigmas.tolist()),
        ))
        self.assertIn("steps=6", options)

if __name__ == "__main__":
    unittest.main()
