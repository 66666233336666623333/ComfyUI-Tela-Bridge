import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import storyboard as sb


def ref(mime):
    return "ref", ("file", b"", mime)


class StoryboardTests(unittest.TestCase):
    def setUp(self):
        self.refs = (ref("image/png"), ref("image/png"), ref("image/png"))
        self.beats = (("面向 <Picture 3> 和 <Picture 1>", (1, 3)), ("<Picture 2> 转身", (2,)), ("空镜", ()))
        self.timing = {"window_count": 3, "windows": {"window_frames": 73, "window_overlap": 22}}

    def compile(self, beats=None, refs=None, common="共享"):
        return sb.compile_plan(self.timing, self.beats if beats is None else beats, common,
                               self.refs if refs is None else refs)

    def test_local_ids_and_global_audio(self):
        plan, report = self.compile(refs=self.refs + (ref("audio/wav"),))
        self.assertEqual(plan[0], {"prompt": "共享\n\n面向 <Picture 2> 和 <Picture 1>", "pictures": [1, 3]})
        self.assertEqual(plan[1], {"prompt": "共享\n\n<Picture 1> 转身", "pictures": [2]})
        self.assertEqual(plan[2], {"prompt": "共享\n\n空镜", "pictures": []})
        self.assertIn("纯文本", report)
        self.assertIn("3→2", report)

    def test_invalid_inputs(self):
        for beats, refs in [(self.beats[:2], self.refs), (self.beats, self.refs[:2]),
                            (self.beats, self.refs + (ref("video/x-matroska"),)),
                            (self.beats, self.refs + (ref("audio/wav"),) * 2),
                            (self.beats, self.refs * 4)]:
            with self.assertRaises(ValueError):
                self.compile(beats, refs)
        for bad in (("<Picture 2>", (1,)), ("", ()), ("a || b", ()), ("a", (3, 3)),
                    ("a", (0,)), ("a", (4,)), ("<Picture 0>", ()), ("a", (True,))):
            with self.assertRaises(ValueError):
                self.compile((bad,) + self.beats[1:])
        with self.assertRaises(ValueError):
            self.compile(common="<Picture 1>")
        self.timing["window_count"] = None
        with self.assertRaises(ValueError):
            self.compile()

    def test_same_reference_and_no_references(self):
        plan, _ = self.compile((("a", (1,)),) * 3, self.refs[:1], "")
        self.assertEqual(plan[2]["prompt"], "a")
        self.assertEqual(self.compile((("a", ()),) * 3, ())[0][0]["pictures"], [])

    def test_window_receipts(self):
        plan = self.compile()[0]
        rows = [{"pictures": w["pictures"], "image_rows": len(w["pictures"]) * 7, "text_rows": 12}
                for w in plan]
        sb.verify(plan, rows)
        for key, value in (("pictures", [2]), ("image_rows", 5), ("text_rows", 0)):
            with self.assertRaises(RuntimeError):
                sb.verify(plan, rows[:2] + [dict(rows[2], **{key: value})])
        with self.assertRaises(RuntimeError):
            sb.verify(plan, rows[:2])
