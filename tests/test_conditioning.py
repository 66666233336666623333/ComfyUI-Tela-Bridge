import sys
import unittest
from pathlib import Path

import torch
from safetensors.torch import load

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import protocol as p


class Conditioning(unittest.TestCase):
    def test_image_roundtrip(self):
        tensors = {"text": torch.randn(1, 17, 5120).bfloat16(),
                   "tags": torch.arange(17).remainder(2).byte(),
                   "ref_0": torch.randn(1, 24, 1, 4, 6), "ref_1": torch.randn(1, 24, 1, 8, 6),
                   "augmentation": torch.tensor([.999, 1.])}
        positive = p.to_conditioning(tensors)
        self.assertEqual(len(positive[0][1]["minimax_refs"]), 2)
        video = torch.randn(1, 24, 2, 8, 12)
        av = {"audio_scaled": torch.randn(1, 32, 2, 8), "audio_scale": torch.tensor([4.])}
        wire = load(p.refine_payload(video, av, 5, positive))
        for key, original in tensors.items():
            self.assertTrue(torch.equal(original, wire[key]), key)
        positive[0][1]["minimax_refs"][1]["kind"] = "video"
        with self.assertRaises(ValueError):
            p.refine_payload(video, av, 5, positive)

    def test_invalid_text(self):
        for text in (torch.zeros(1, 32, 768), torch.zeros(2, 2, 5120), torch.full((1, 1, 5120), float("nan"))):
            with self.assertRaises(ValueError):
                p.condition_tensors([[text, {}]])
