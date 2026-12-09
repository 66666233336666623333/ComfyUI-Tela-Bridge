import io
import sys
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

import av
import torch
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import media


class References(unittest.TestCase):
    def test_images_and_keyframes(self):
        x = torch.rand(3, 32, 64, 3)
        refs = list(media.pictures(x))
        self.assertEqual(len(refs), 3)
        self.assertEqual(Image.open(io.BytesIO(refs[1][1][1])).size, (64, 32))
        with self.assertRaises(ValueError):
            list(media.pictures(x, "first_frame"))

    def test_sound(self):
        data = media.sound(dict(waveform=torch.rand(1, 2, 1000), sample_rate=32000))[1][1]
        with wave.open(io.BytesIO(data)) as f:
            self.assertEqual((f.getnchannels(), f.getframerate(), f.getnframes()), (2, 32000, 1000))

    def test_movie(self):
        x = torch.rand(5, 32, 64, 3)
        video = SimpleNamespace(get_components=lambda: SimpleNamespace(images=x, frame_rate=24))
        encoded = media.movie(video)[1][1]
        with av.open(io.BytesIO(encoded)) as stream:
            frames = list(stream.decode(video=0))
            self.assertEqual(len(frames), 5)
            for a, b in zip(frames, x):
                self.assertTrue((a.to_ndarray(format="rgb24") == media.rgb(b)).all())
