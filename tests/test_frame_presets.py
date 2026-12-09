import json
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import segments
import timeline
import timing


def spec(n=2, w=141, o=56):
    d = json.loads(segments.DEFAULT)
    d.update(count=n, segment_frames=w, overlap_frames=o,
             scenes=[dict(prompt=f"scene {i}", images=[]) for i in range(n)])
    return d


class NativeFrames(unittest.TestCase):
    def test_all_presets(self):
        self.assertEqual(tuple(timeline.LENGTHS), tuple(f for f in range(96, 361) if f % 17 == 5))
        for w in timeline.LENGTHS:
            for o in range(22, w, 17):
                p = timeline.layout(spec(3, w, o))
                self.assertEqual(p["frames"], w + 2 * (w-o))
                self.assertEqual(p["output"], p["frames"])
                self.assertEqual([r["overlap"] for r in p["ranges"]], [0, o, o])
                self.assertEqual(p["windows"]["window_overlap"], o)
                self.assertEqual(p["window_count"], 3)
                self.assertEqual(p["ranges"][-1]["new"], w-o)
                # Reproduce choose_window_stride in Tela pack.cpp.
                win_t = (w-5)//17*5+2
                want = max(5, min(win_t-5, round(o*5/17)))
                self.assertEqual(((win_t-want+2)//5)*17, w-o)

    def test_limits(self):
        self.assertEqual(timeline.layout(spec(7))["output"], 651)
        self.assertEqual(timeline.layout(spec(1,345))["output"],345)
        self.assertEqual(timeline.layout(spec(164,107,90))["output"],2878)
        with self.assertRaisesRegex(ValueError,"2878"):
            timeline.layout(spec(165,107,90))
        for key, values in [("segment_frames",[90, 96, 144, 360, 362, True, 141.0]),
                            ("overlap_frames",[0,5,21,48,141,False,"56"])]:
            for x in values:
                with self.assertRaises(ValueError):
                    timeline.layout({**spec(),key:x})
        for patch in [{"segment_seconds":5},{"scenes":{"2":{"seconds":4}}},
                      {"scenes":{"2":{"overlap_frames":107,"frames":107}}},
                      {"scenes":{"1":{"frames":124.0}}}]:
            with self.assertRaises(ValueError):
                segments.plan(segments.patch(spec(),patch))

    def test_mixed(self):
        d = segments.patch(spec(3,107,22),{"scenes":{"2":{"frames":345,"overlap_frames":39},
                                                   "3":{"frames":124,"overlap_frames":90}}})
        item = segments.plan(d)
        p = item["timing"]
        self.assertEqual(p["output"],107+306+34)
        self.assertEqual(p["output"],p["frames"])
        self.assertEqual([r["new"] for r in p["ranges"]],[107,306,34])
        self.assertEqual([r["overlap"] for r in p["ranges"]],[0,39,90])
        self.assertEqual(p["starts"][-1]+107,p["frames"])
        self.assertEqual([beat["start_frame"] for beat in item["plan"]],p["starts"])
        for a,b in zip(p["starts"],p["starts"][1:]):
            self.assertIn(107-b+a,range(22,107,17))
        self.assertEqual(item["plan"][-1]["prompt"],"scene 2")
        d["window_blend"]="average"
        with self.assertRaisesRegex(ValueError, "pin"):
            timeline.layout(d)

    def test_no_crop(self):
        import torch
        p = timeline.layout(spec())
        images = torch.zeros(p["frames"],1,1,3)
        out, pcm = timing.finish(images,{"sample_rate":32000,"waveform":torch.zeros(1,2,1)},p)
        self.assertIs(out,images)
        self.assertEqual(pcm["waveform"].shape[-1], round(226*32000/24))
