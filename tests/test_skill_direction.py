"""Check the portable directing helper against the actual Bridge compiler."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "tela-h3"
sys.path.insert(0, str(ROOT))
import segments
import timeline
sys.path.append(str(SKILL / "scripts"))
import direction


def example(name):
    return json.loads((SKILL / "references" / name).read_text(encoding="utf8"))


class Direction(unittest.TestCase):
    def setUp(self):
        self.base = json.loads(segments.DEFAULT)
        self.patch = example("multi.json")
        self.data = segments.patch(self.base, self.patch)
        self.timing = timeline.layout(self.data)

    def test_partial_preview_preserves_overrides_and_hides_content(self):
        self.data["scenes"][1]["frames"] = 124
        patch = {"count": 3, "scenes": {"2": {"overlap_frames": 39}, "3": {"frames": 141}}}
        preview = direction.schedule(self.data, patch)
        self.assertEqual(timeline.layout(preview), timeline.layout(segments.patch(self.data, patch)))
        self.assertEqual(len(self.data["scenes"]), 2)
        self.assertNotIn("prompt", json.dumps(preview))
        self.assertNotIn("images", json.dumps(preview))
        patch["scenes"]["2"]["frames"] = None
        self.assertEqual(timeline.layout(direction.schedule(self.data, patch)),
                         timeline.layout(segments.patch(self.data, patch)))
        for bad in [{"count": 169}, {"count": True}, {"segment_seconds": 5}, {"scenes": []},
                    {"scenes": {"3": {}}}, {"scenes": {"01": {}}}, {"scenes": {"2": {"seconds": 3}}}]:
            with self.assertRaises(ValueError, msg=str(bad)):
                direction.schedule(self.data, bad)

    def test_half_open_ownership_and_slots(self):
        a, b = direction.report(self.timing, self.data)["scenes"]
        self.assertEqual(a["pictures"], {"3": 1, "7": 2})
        self.assertEqual(b["pictures"], {"1": 1, "2": 2})
        self.assertEqual(b["span"], [85, 192])
        self.assertEqual(b["carry"], [85, 107])
        self.assertEqual(b["new"], [107, 192])
        self.assertEqual(b["local_new"], [22, 107])
        self.assertEqual(b["new_seconds"], [4.458, 8.0])
        self.assertEqual(b["new_duration_seconds"], 3.542)
        for i, row in enumerate(segments.plan(self.data)["plan"]):
            self.assertTrue(row["prompt"].startswith(self.data["common_prompt"] + "\n\n"))
            self.assertNotIn("<Picture 7>", row["prompt"])
        d = segments.patch(self.base, example("frames.json"))
        shots = direction.report(timeline.layout(d), d)["scenes"]
        self.assertEqual(shots[0]["anchors"], {"first_frame": 0})
        self.assertEqual(shots[1]["anchors"], {"last_frame": 191})
        d["scenes"][1]["first_frame"] = d["scenes"][1]["last_frame"]
        self.assertEqual(direction.report(timeline.layout(d), d)["scenes"][1]["anchors"]["first_frame"], 85)

    def test_cues_never_use_carry_or_the_next_frame(self):
        def check(**kw):
            return direction.report(self.timing, self.data, [
                dict({"scene": 2, "kind": "action", "start": 107, "end": 192}, **kw)])
        check()
        check(start=191)
        for bad in [dict(start=106), dict(end=193), dict(end=107), dict(scene=True), dict(scene=0),
                    dict(scene=3), dict(start=107.0), dict(kind="dialogue"), dict(kind="anything")]:
            with self.assertRaises(ValueError, msg=str(bad)):
                check(**bad)
        with self.assertRaises(ValueError):
            direction.report(self.timing, self.data, {"scene": 2})

    def test_single_auto_and_extreme_overlap(self):
        single = timeline.layout({**self.data, "count": 1})
        self.assertIsNone(direction.report(single)["scenes"][0]["windows"])
        tiny = timeline.layout({**self.data, "overlap_frames": 90})
        report = direction.report(tiny)
        self.assertEqual(report["scenes"][1]["new"], [107, 124])
        self.assertTrue(report["warnings"])

    def test_line_attached_to_wrong_speaker_and_duplicate(self):
        self.data["scenes"][0]["prompt"] = "(S2) <d>[Chinese] 开门。</d>"
        self.data["scenes"][1]["prompt"] = "(S1) <d>[Chinese] 等等。</d> (S2) <d>[Chinese] 开门。</d>"
        cue = dict(scene=2, kind="dialogue", speaker="S1", text="开门。", start=128, end=165)
        notes = direction.report(self.timing, self.data, [cue])
        self.assertIn("说话人", "".join(notes["warnings"]))
        self.assertIn("重复", "".join(notes["warnings"]))
        cue["speaker"] = "S2"
        self.assertNotIn("说话人", "".join(direction.report(self.timing, self.data, [cue])["warnings"]))

    def test_split_reports_all_physical_windows_and_repeated_lines(self):
        self.data["scenes"][1].update(frames=345, overlap_frames=39)
        self.data["common_prompt"] = "<Picture 3> (S1) <d>[Chinese] 你好。</d>"
        self.data["scenes"][1]["prompt"] = self.data["scenes"][0]["prompt"]
        result = direction.report(timeline.layout(self.data), self.data)
        b = result["scenes"][1]
        self.assertEqual(b["new"], [107, 413])
        self.assertEqual([w["span"] for w in b["windows"]], [[85,192],[170,277],[255,362],[306,413]])
        self.assertEqual(b["windows"][-1]["local_new"], [56,107])
        for keyword in ("复用", "公共", "相同"):
            self.assertIn(keyword, "".join(result["warnings"]))

    def test_drama_sidecar_and_actual_windows(self):
        patch, cues = example("drama.json"), example("drama-cues.json")
        d = segments.patch(self.base, patch)
        compiled = segments.plan(d)
        t = timeline.layout(direction.schedule(self.base, patch))
        self.assertEqual(compiled["timing"], t)
        result = direction.report(t, d, cues)
        self.assertEqual(result["warnings"], [])
        self.assertEqual([s["new"] for s in result["scenes"]], [[0,141],[141,226],[226,311]])
        self.assertEqual(result["scenes"][1]["local_new"], [39,124])
        self.assertEqual(result["scenes"][1]["windows"][0]["local_new"], [56,141])
        self.assertEqual([w["start_frame"] for w in compiled["plan"]], [0,85,170])
        self.assertEqual(sum(w["prompt"].count("<d>") for w in compiled["plan"]), 1)
        line = next(c for c in cues if c["kind"] == "dialogue")
        line["end"] = line["start"] + 1
        self.assertIn("语速", "".join(direction.report(t, d, cues)["warnings"]))
        line["text"] = "错词。"
        self.assertIn("逐字", "".join(direction.report(t, d, cues)["warnings"]))
