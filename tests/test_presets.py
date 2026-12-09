import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import presets
import upscale


class CanvasTests(unittest.TestCase):
    def test_reference_canvases(self):
        h3 = [wh for label, wh in presets.SIZES.items() if label.startswith("H3 ")]
        self.assertEqual(h3, [(1536, 672), (1344, 768), (1024, 768),
                              (768, 768), (768, 1024), (768, 1344)])
        for size in [(736, 1312), (736, 1024), (832, 480), (1024, 576), (1312, 736)]:
            self.assertEqual(presets.resolve(presets.label_for(*size)), size)
        self.assertIn("≈16:9", presets.label_for(1344, 768))
        self.assertIn("7:4", presets.label_for(1344, 768))
        self.assertNotIn("≈", presets.label_for(1024, 576))

    def test_all_labels_and_invalid_selection(self):
        self.assertEqual(len(presets.SIZES), len(set(presets.SIZES.values())))
        for label, (w, h) in presets.SIZES.items():
            self.assertEqual((w % 32, h % 32), (0, 0))
            self.assertIn(f"{w}×{h}", label)
            self.assertIn(presets.aspect(w, h), label)
        with self.assertRaises(ValueError):
            presets.resolve("123x456")


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.models = ["minimax_h3_latent_upscaler_2d_conv_v1_bf16.safetensors",
                       "minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors"]
        self.latent = {"samples": SimpleNamespace(shape=(1, 24, 22, 82, 46), dtype="bf16")}
        self.out = {"samples": SimpleNamespace(shape=(1, 24, 22, 102, 58), dtype="bf16")}
        self.registry = {name: Mock() for name in ["MinimaxH3LatentUpscalerNode2D", "MinimaxH3LatentUpscaler3D"]}
        for node in self.registry.values():
            node.execute.return_value = (self.out,)

    def run_switch(self, use_3d, **kwargs):
        return upscale.dispatch(self.registry, self.models, self.latent, use_3d, 1.25, **kwargs)

    def test_same_input_and_scale_both_branches(self):
        for use_3d in (False, True):
            out, info = self.run_switch(use_3d, sharpness_2d=4, chunk_frames_2d=16)
            self.assertIs(out, self.out)
            self.assertIn("928×1632", info)
            self.assertIn("3D" if use_3d else "2D", info)
        two, three = self.registry.values()
        shared = dict(latent=self.latent, mode={"mode": "scale by multiplier", "scale": 1.25},
                      align=32, force_unload=True, device="cuda", precision="bf16")
        two.execute.assert_called_once_with(**shared, model_name=self.models[0], sharpness=4,
            temporal_chunking={"temporal_chunking": "chunked", "chunk_frames": 16})
        three.execute.assert_called_once_with(**shared, model_name=self.models[1], enable_temporal_chunking=True)

    def test_missing_inactive_branch(self):
        self.models.pop()
        del self.registry["MinimaxH3LatentUpscaler3D"]
        self.run_switch(False, chunking=False, model_3d="absent")
        args = next(iter(self.registry.values())).execute.call_args.kwargs
        self.assertEqual(args["temporal_chunking"], {"temporal_chunking": "single pass"})
        with self.assertRaisesRegex(RuntimeError, "3D"):
            self.run_switch(True)

    def test_incompatible_or_missing_model(self):
        with self.assertRaisesRegex(ValueError, "3D"):
            self.run_switch(True, model_3d=self.models[0])
        self.models.pop()
        with self.assertRaisesRegex(ValueError, "3D"):
            self.run_switch(True)

    def test_abnormal_output(self):
        self.out["samples"].shape = (1, 24, 21, 102, 58)
        with self.assertRaises(ValueError):
            self.run_switch(True)
        self.latent["samples"].shape = (1, 16, 22, 82, 46)
        with self.assertRaises(ValueError):
            self.run_switch(False)
