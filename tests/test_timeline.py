import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import timeline


def settings(n=7, length=6, overlap=2):
    return dict(count=n, segment_seconds=length, overlap_seconds=overlap, window_blend="pin", window_rope="local")


def payload(rows, **kwargs):
    data = dict(settings(len(rows)), version=1, common_prompt="", scenes=[
        dict(prompt=p, pictures=ids) for p, ids in rows])
    return json.dumps({**data, **kwargs})


class Timeline(unittest.TestCase):
    def test_pin_and_aligned_tail(self):
        p = timeline.layout(settings())
        self.assertEqual((p["output"], p["frames"], p["window_count"]), (720, 736, 7))
        self.assertEqual([r["start"] for r in p["ranges"]], [0,102,204,306,408,510,578])
        self.assertEqual([r["overlap"] for r in p["ranges"]], [0,56,56,56,56,56,90])
        self.assertEqual(p["ranges"][-1]["new"], 52)
        self.assertEqual(p["windows"]["window_blend"], "pin")
        self.assertEqual(p["max_count"], 29)

    def test_exactly_one_prompt_per_window(self):
        for n, length, overlap in [(3,5,2), (7,5,2), (3,3,0), (2,3,1), (4,6,2), (15,6,2), (29,6,2),
                                   (10,10,1), (2,60,1), (168,1.34,.63)]:
            with self.subTest(n=n, length=length, overlap=overlap):
                p = timeline.layout(settings(n, length, overlap))
                win = p["windows"]["window_frames"]
                shared = p["windows"]["window_overlap"]
                self.assertTrue(win >= 39 and win % 17 == 5 and 0 < shared < win)
                # Independent reconstruction of Tela choose_window_stride / plan_windows.
                w = 5 * ((win - 5 + 8)//17) + 2
                desired = min(w-5, max(5, round(shared*5/17)))
                stride = min(w-5, max(5, ((w-desired+2)//5)*5))
                last = (p["frames"]-5)//17*5 + 2 - w
                starts = list(range(0, last, stride)) + [last]
                self.assertEqual(len(starts), n)
                self.assertEqual([r["start"] for r in p["ranges"]], [s//5*17 for s in starts])
                self.assertEqual(sum(r["new"] for r in p["ranges"]), p["output"])
                self.assertGreater(min(r["new"] for r in p["ranges"]), 0)

    def test_boundaries(self):
        self.assertEqual(timeline.layout(settings(1,119.92,0))["frames"], 2878)
        self.assertEqual(timeline.layout(settings(1,.05,0))["output"], 1)
        for args in [(1,120,0),(2,60,0),(0,3,1),(169,1,0),(2,3,3),(2,3,-1),
                     (2,.5,.3),(2,float("inf"),0),(True,3,1),(2,3,True),(30,6,2)]:
            with self.assertRaises(ValueError, msg=str(args)):
                timeline.layout(settings(*args))
        for key, value in [("window_rope","invalid"), ("window_blend","wrong"), ("count",2.5)]:
            with self.assertRaises(ValueError):
                timeline.layout({**settings(), key:value})

    def test_one_segment_only_keeps_selected_images(self):
        def ref(name, mime="image/png"):
            return ("ref", (name, b"", mime))
        refs = (ref("a"), ref("b"), ref("spoken", "audio/wav"))
        story, _, _ = timeline.compile_story(payload([("看向 <Picture 2>", [2])]), refs)
        self.assertEqual(story["plan"], [{"prompt":"看向 <Picture 1>", "pictures":[2]}])
        self.assertEqual(story["references"], refs[1:])
        self.assertEqual(story["timing"]["windows"]["window_frames"], 0)
        story, _, _ = timeline.compile_story(payload([("纯文本", [])]), refs)
        self.assertEqual(story["references"], refs[-1:])

    def test_saved_inactive_rows_and_validation(self):
        raw = payload([("a", []), ("b", []), ("", [7])], count=2, common_prompt="共享")
        story, _, _ = timeline.compile_story(raw, ())
        self.assertEqual([w["prompt"] for w in story["plan"]], ["共享\n\na","共享\n\nb"])
        for bad in ("{", "null", "{}", payload([("",[])]), payload([("a",[])], count=4),
                    payload([("a",[1,1])]), payload([("a",[False])]), payload([("a",["1"])]),
                    payload([("a",[10])]), payload([("a",[])],version=2),
                    payload([("a",[])], common_prompt="<Picture 2>")):
            with self.assertRaises(ValueError):
                timeline.validate(bad)
        with self.assertRaises(ValueError):
            timeline.compile_story(payload([("a",[2])]), ())
