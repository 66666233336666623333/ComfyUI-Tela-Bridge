import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import av
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import controls
import media


class Controls(unittest.TestCase):
    def setUp(self):
        self.a = dict(waveform=torch.linspace(-.8, .8, 9600).reshape(1, 2, 4800), sample_rate=24000)
        self.image = torch.rand(1, 32, 64, 3)
        self.video = SimpleNamespace(get_components=lambda: SimpleNamespace(
            images=self.image.repeat(5, 1, 1, 1), audio=self.a, frame_rate=24))

    def test_selector(self):
        refs, report = media.selected(True, image_1=None, image_8=self.image, video_2=self.video)
        self.assertIn("image_8 → <Picture 1>", report)
        self.assertIn("video_2.audio → <Audio 1>", report)
        self.assertIn("video_2 → <Video 1>", report)
        media.validate(refs, "forced")
        with av.open(io.BytesIO(refs[1][1][1])) as f:
            audio = list(f.decode(audio=0))
            pcm = torch.cat([torch.from_numpy(x.to_ndarray()).reshape(-1, 2) for x in audio])
            self.assertEqual(audio[0].sample_rate, 24000)
            torch.testing.assert_close(pcm.float() / 32767, self.a["waveform"][0].t(), atol=.00004, rtol=0)
        refs, report = media.selected(False, video_3=self.video, audio_2=self.a)
        self.assertIn("audio_2 → <Audio 1>", report)
        with av.open(io.BytesIO(refs[0][1][1])) as f:
            self.assertFalse(f.streams.audio)
        media.validate(refs, "forced")
        with self.assertRaises(ValueError):
            media.validate(refs[:1], "forced")

    def test_collisions(self):
        for slots in (dict(video_2=self.video, audio_2=self.a), dict(audio_1=self.a, audio_3=self.a)):
            with self.assertRaises(ValueError):
                media.selected(True, **slots)
        refs, report = media.selected(True, video_1=self.video, video_3=self.video)
        self.assertIn("video_3.audio → <Audio 2>", report)
        with self.assertRaises(ValueError):
            media.validate(refs, "forced")
        with self.assertRaises(ValueError):
            media.validate(refs, "generate", 73)
        media.validate((*refs, media.sound(self.a)), "forced")
        with self.assertRaises(ValueError):
            media.selected(True, image_1=self.image.repeat(10, 1, 1, 1))

    def test_stack(self):
        base = {"loras": []}
        one = controls.stack(base, [(True, "a.safetensors", 1.), (False, "None", 1.)])
        two = controls.stack(one, [(True, "b.safetensors", -.2), (True, "a.safetensors", .5)])
        self.assertEqual([r["weight"] for r in two["loras"]], [1., -.2, .5])
        self.assertEqual(len(one["loras"]), 1)
        self.assertFalse(base["loras"])
        for name, weight in (("None", 1), ("../x", 1), ("a", float("nan")), ("a", 11), ("a", True)):
            with self.assertRaises(ValueError):
                controls.stack(base, [(True, name, weight)])
        with self.assertRaises(ValueError):
            controls.stack(base, [(True, "a", 1)] * 17)

    def test_windows(self):
        plan = controls.windows(73, 22, "average", "local")
        controls.check_cfg(plan, 73, 2.)
        with self.assertRaises(ValueError):
            controls.check_cfg(plan, 124, 2.)
        for w, o in ((73, 73), (40, 0), (22, 5), (0, -1)):
            with self.assertRaises(ValueError):
                controls.windows(w, o, "pin", "global")
