import importlib.util
from pathlib import Path
import sys
import unittest

import torch
from safetensors.torch import load, save

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import protocol as p


class Wire(unittest.TestCase):
    def setUp(self):
        self.video = torch.arange(24 * 22 * 6 * 4, dtype=torch.float32).view(1, 24, 22, 6, 4)
        self.av = {"audio_scaled": torch.randn(1, 32, 2, 122), "audio_scale": torch.tensor([4.])}

    def test_alignment(self):
        x = torch.arange(74400).float().unsqueeze(1).expand(-1, 2)
        y = p.align_pcm(x, 32000, 56, "generate")
        self.assertEqual(len(y), 74667)
        self.assertTrue(torch.equal(y[:len(x)], x))
        self.assertFalse(y[len(x):].count_nonzero())
        self.assertIs(p.align_pcm(x, 32000, 56, "forced"), x)
        with self.assertRaises(ValueError):
            p.align_pcm(x[:100], 32000, 56, "generate")

    def test_checkpoint_receipt(self):
        p.check_options({"model":"a"}, {"model":"a"})
        with self.assertRaises(RuntimeError):
            p.check_options({"model":"b"}, {"model":"a"})

    def test_applied_options(self):
        cfg = dict(window_frames=73, frames=124, loras=[dict(name="turbo", weight=.7)])
        job = dict(windows=[dict(video_begin=0, video_len=22, audio_begin=0, audio_len=122),
                            dict(video_begin=15, video_len=22, audio_begin=85, audio_len=122)],
                   loras=[dict(name="turbo", weight=.699999988)])
        p.check_options(job, cfg)
        for bad in (dict(windows=[]), dict(windows=job["windows"][:1]),
                    dict(loras=[]), dict(loras=[dict(name="other", weight=.7)])):
            with self.assertRaises(RuntimeError):
                p.check_options(dict(job, **bad), cfg)

    def test_order(self):
        x = self.video.transpose(-2, -1)
        data = load(p.refine_payload(x, self.av, 73))
        self.assertTrue(torch.equal(data["video"], x))
        self.assertTrue(data["video"].is_contiguous())
        for k, v in self.av.items():
            self.assertTrue(torch.equal(data[k], v))

    def test_invalid(self):
        for bad in (self.video[:, :23], self.video[:, :, :-1], self.video[..., :-1],
                    self.video.expand(2, -1, -1, -1, -1), self.video * float("nan")):
            with self.assertRaises(ValueError):
                p.refine_payload(bad, self.av, 73)
        with self.assertRaises(ValueError):
            p.refine_payload(self.video, dict(self.av, audio_scale=torch.zeros(1)), 73)

    def test_pcm(self):
        pcm = torch.tensor([[0.1, -0.2], [0.3, -0.4], [0.4, -0.5]])
        values = dict(video=self.video, pcm=pcm, **self.av)
        raw = save(values, metadata={"format":"tela-h3-v1","fps":"24","frames":"73","audio_rate":"32000"})
        x, audio, av, _ = p.unpack(raw, dict(frames=73, width=64, height=96), True)
        self.assertTrue(torch.equal(audio["waveform"], pcm.t()[None]))
        self.assertTrue(torch.equal(x["samples"], self.video))
        self.assertTrue(torch.equal(av["audio_scaled"], self.av["audio_scaled"]))

    def test_mie(self):
        src = ROOT.parent / "references" / "ComfyUI-Mie-Tela" / "refine_request.py"
        if not src.exists():
            self.skipTest("Mie reference checkout not present")
        spec = importlib.util.spec_from_file_location("mie_reference", src)
        mie = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mie)
        for steps, strength in ((2, .25), (4, .35), (6, .42), (8, 1.), (20, .01)):
            expected = mie.simple_refine_sigmas(steps, strength)
            self.assertTrue(torch.equal(p.sigmas(steps, strength), expected))

    def test_schedule(self):
        for steps, strength in ((0, .5), (2, 0), (2, 1.1)):
            with self.assertRaises(ValueError):
                p.sigmas(steps, strength)
        for s in ([1., .8, .9, 0.], [1., 1., 0.], [.5, .1], [float("nan"), 0.]):
            with self.assertRaises(ValueError):
                p.schedule(torch.tensor(s))


if __name__ == "__main__":
    unittest.main()
