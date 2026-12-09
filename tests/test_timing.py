import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog
import timing


class Duration(unittest.TestCase):
    def test_exact(self):
        for seconds, out, native in ((1, 24, 39), (2.5, 60, 73), (3, 72, 73),
                                     (3.04, 73, 73), (5, 120, 124), (10, 240, 243),
                                     (119.92, 2878, 2878)):
            plan = timing.plan(seconds, 1, 1.)
            self.assertEqual((plan["output"], plan["frames"]), (out, native))
            self.assertEqual(plan["windows"]["window_frames"], 0)
        for k in range(5, 2879, 17):
            self.assertEqual(timing.plan(k/24, 1, 0)["frames"], k)

    def test_windows(self):
        for n, expected, full in [(2, 120, 124), (4, 216, 226)]:
            x = timing.plan(3, n, 1.)
            self.assertEqual((x["output"], x["frames"]), (expected, full))
            self.assertEqual(x["windows"]["window_frames"], 73)
            self.assertEqual(x["windows"]["window_overlap"], 22)
            self.assertEqual(x["window_count"], n)
        self.assertEqual(timing.plan(3, 2, 0)["output"], 144)
        self.assertEqual(timing.plan(5.5, 3, .75)["output"], 360)
        for args in ((0,1,0), (3,0,0), (3,2,3), (5,2,-.2), (50,3,1), (float("nan"),1,0)):
            with self.assertRaises(ValueError):
                timing.plan(*args)

    def test_trim(self):
        plan = timing.plan(3, 1, 1)
        video = torch.arange(73.).reshape(73,1,1,1)
        for rate, n in ((32000, 97333), (48000, 140001)):
            wave = torch.randn(1, 2, n)
            x, a = timing.finish(video, dict(waveform=wave, sample_rate=rate), plan)
            self.assertEqual(len(x), 72)
            self.assertEqual(x[-1].item(), 71.)
            self.assertEqual(a["waveform"].shape, (1,2,3*rate))
            keep = min(3*rate, n)
            self.assertTrue(torch.equal(a["waveform"][..., :keep], wave[..., :keep]))
            self.assertFalse(a["waveform"][..., keep:].count_nonzero())
        with self.assertRaises(ValueError):
            timing.finish(video[:70], a, plan)


class Models(unittest.TestCase):
    def test_layout(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "example-ref2va.safetensors"
            def write(values):
                header = json.dumps(values).encode()
                file.write_bytes(struct.pack("<Q",len(header)) + header)
                return catalog.inspect_model(file)
            table = {"adaln_t_table":{"shape":[1025,8]}}
            q = "blocks.0.attn.qkv_proj."
            nv = {q+"weight":{"dtype":"U8","shape":[21504,2688]}, q+"weight_scale_2":{}}
            self.assertEqual(write({**table, **nv})[0], "NVFP4")
            self.assertIsNone(write({**table, **nv, q+"comfy_quant":{}})[0])
            self.assertIsNone(write(nv)[0])
            self.assertIsNone(write({**table, q+"weight":{"dtype":"I8","shape":[21504,4032]}})[0])
            self.assertEqual(write({**table, q+"q_weight":{}, q+"w_scale":{}})[0], "W4A8")
            mixed = {"model.diffusion_model.adaln_t_table":{"shape":[1025,8]},
                     q+"q_weight":{}, q+"w_scale":{}}
            self.assertEqual(write(mixed)[0], "W4A8")
            file.write_bytes(b"bad")
            self.assertIsNone(catalog.inspect_model(file)[0])

    def test_server_catalog(self):
        info = {"default_model": "A"}
        entries = [dict(id="A", family="h3", capabilities={"video": True}),
                   dict(id="B", family="h3", capabilities={"video": False})]
        self.assertEqual(catalog.check_selected(info, "default", entries), "A")
        for name in ("B", "missing"):
            with self.assertRaises(ValueError):
                catalog.check_selected(info, name, entries)

    def test_modes(self):
        catalog.check_family("h3-ref2va.safetensors", False)
        catalog.check_family("h3_fl2va.safetensors", True)
        for name, want_fl in (("h3_ref2va.safetensors", True), ("h3-fl2va.safetensors", False)):
            with self.assertRaises(ValueError):
                catalog.check_family(name, want_fl)
