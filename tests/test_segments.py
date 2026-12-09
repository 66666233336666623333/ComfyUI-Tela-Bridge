import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import timeline
import segments
import storyboard


def sample():
    return dict(version=1, count=3, segment_seconds=4, overlap_seconds=1, window_blend="pin",
                window_rope="local", media_mode="files", common_prompt="", scenes=[
                    dict(prompt="a <Picture 1>", images=["a.png"], seconds=3),
                    dict(prompt="b", images=["b.png"], seconds=2),
                    dict(prompt="c", images=["a.png"], seconds=6)])


class Segments(unittest.TestCase):
    def test_audio_tag_requires_active_external_track(self):
        d = sample()
        d["common_prompt"] = "同步 <Audio 1>"
        for track in (None, {"path":"guide.wav", "enabled":False}):
            d["audio"] = track
            with self.assertRaisesRegex(ValueError,"音频"):
                segments.plan(d)
        d["audio"] = "guide.wav"
        self.assertEqual(segments.plan(d)["files"][-1], ("guide.wav", "audio"))
        d["common_prompt"] = "<Audio 2>"
        with self.assertRaisesRegex(ValueError,"音频"):
            segments.plan(d)

    def test_variable(self):
        p = timeline.layout(sample())
        self.assertEqual(p["output"], 216)
        self.assertEqual(p["frames"], 226)
        self.assertEqual(p["ranges"][0]["end"], 73)
        self.assertEqual(p["ranges"][1]["end"], 90)
        self.assertEqual(p["ranges"][-1]["end"], 216)
        self.assertEqual(p["owners"], [0,1,2,2,2])
        self.assertEqual(sum(r["new"] for r in p["ranges"]),216)
        with self.assertRaises(ValueError):
            timeline.layout(segments.patch(sample(), {"scenes":{"2":{"seconds":1}}}))
        with self.assertRaises(ValueError):
            timeline.layout(segments.patch(sample(), {"scenes":{"3":{"seconds":119}}}))

    def test_local_numbers(self):
        d=sample()
        for i, row in enumerate(d["scenes"]):
            row.update(images=[f"{i}-{n}.png" for n in range(9)],prompt="<Picture 9>")
        spec=segments.plan(d)
        self.assertEqual(len(spec["files"]),27)
        self.assertEqual(spec["plan"][1]["pictures"],list(range(10,19)))
        self.assertEqual(spec["plan"][-1]["pictures"],list(range(19,28)))
        self.assertEqual(spec["plan"][1]["prompt"],"<Picture 9>")
        self.assertEqual([r["start_frame"] for r in spec["plan"]],[0,17,68,119,153])
        d["scenes"][0]["images"].append("extra.png")
        with self.assertRaises(ValueError):
            segments.plan(d)

    def test_patch(self):
        d=sample()
        v=segments.patch(d,{"count":2,"scenes":{"1":{"seconds":4,"prompt":"changed","images":[]}}})
        self.assertEqual(v["scenes"][0]["prompt"],"changed")
        self.assertEqual(len(v["scenes"]),3)
        self.assertEqual(d,sample())
        for patch in [{"count":True},{"scenes":{"0":{}}},{"scenes":{"4":{}}},{"foo":1},
                      {"scenes":{"2":{"video":"bad.mp4"}}},{"scenes":{"1":{"images":["a.png","a.png"]}}},
                      {"scenes":{"1":{"prompt":"<Picture 2>"}}},{"scenes":{"1":{"seconds":False}}}]:
            with self.assertRaises(ValueError, msg=str(patch)):
                segments.plan(segments.patch(d,patch))
        one=segments.patch(d,{"count":1,"scenes":{"1":{"seconds":5}}})
        self.assertEqual(timeline.layout(one)["output"],120)

    def test_selector_slots_and_remap(self):
        d = sample()
        d["scenes"][0].update(prompt="a <Picture 3>", images=[
            {"path":"missing.png", "enabled":False}, None, "z.png"])
        d["scenes"][1].update(prompt="b <Picture 1>", images=["z.png", "b.png"])
        d["scenes"][2].update(images=[None, {"path":"z.png","enabled":False}])
        spec = segments.plan(d)
        self.assertEqual(spec["files"], [("z.png","image"),("b.png","image")])
        self.assertEqual(spec["plan"][0]["prompt"], "a <Picture 1>")
        self.assertEqual([row["pictures"] for row in spec["plan"]], [[1],[1,2],[],[],[]])
        with tempfile.TemporaryDirectory() as tmp:
            for f in ("z.png","b.png"):
                (Path(tmp)/f).touch()
            segments.inspect_data(d,tmp)
        d["scenes"][0]["prompt"]="a <Picture 1>"
        with self.assertRaisesRegex(ValueError,"未勾选"):
            segments.plan(d)

    def test_agent_slot_updates_are_independent(self):
        d = sample()
        d["scenes"][1]["images"] = ["a.png", "b.png"]
        updated = segments.patch(d,{"scenes":{"2":{"image_slots":{"1":False,"9":"c.png"}}}})
        self.assertEqual(d["scenes"][1]["images"],["a.png","b.png"])
        self.assertEqual(segments.plan(updated)["plan"][1]["pictures"],[2,3])
        self.assertEqual(updated["scenes"][1]["images"][0],{"path":"a.png","enabled":False})
        restored = segments.patch(updated,{"scenes":{"2":{"image_slots":{"1":True,"2":None}}}})
        self.assertEqual(segments.plan(restored)["plan"][1]["pictures"],[1,2])
        invalid = [{"image_slots":{"0":True}}, {"image_slots":{"10":"a.png"}},
                   {"image_slots":{"7":True}}, {"image_slots":{"1":False},"images":[]},
                   {"images":[{"path":"a.png","enabled":1}]},
                   {"images":[{"path":"../file.jpg","enabled":False}]}]
        for change in invalid:
            with self.assertRaises(ValueError,msg=str(change)):
                segments.plan(segments.patch(d,{"scenes":{"2":change}}))

    def test_video_and_audio_can_be_parked(self):
        d = sample()
        d["scenes"][0]["video"] = {"path":"first.mp4","enabled":False}
        d["audio"] = {"path":"global.wav","enabled":True}
        self.assertEqual(segments.plan(d)["files"][-1],("global.wav","audio"))
        d["scenes"][0]["video"]["enabled"]=True
        with self.assertRaises(ValueError):
            segments.plan(d)
        d["audio"]["enabled"]=False
        self.assertEqual(segments.plan(d)["files"][-1],("first.mp4","video"))
        d["scenes"][0]["video"]["enabled"]=False
        d["scenes"][0]["prompt"]="<Video 1>"
        with self.assertRaises(ValueError):
            segments.plan(d)

    def test_file_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"a.png").write_bytes(b"data")
            self.assertEqual(segments.resolve(root,"a.png","image"),root.resolve()/"a.png")
            for path in ("../a.png","D:/a.png","a.png:stream","./a.png","a.png/../a.png","\\a.png","missing.png","NUL.png"):
                with self.assertRaises(ValueError,msg=path):
                    segments.resolve(root,path,"image")

    def test_video_and_receipt(self):
        d=sample()
        d["scenes"][0]["video"]="test.mp4"
        spec=segments.plan(d)
        self.assertTrue(spec["plan"][0]["video"])
        self.assertTrue(all("video" not in r for r in spec["plan"][1:]))
        w=[dict(video_begin=b["start_frame"]//17*5,video_len=22,video=b.get("video",False),
                pictures=b["pictures"],image_rows=5,text_rows=3) for b in spec["plan"]]
        storyboard.verify(spec["plan"],w)
        for k,value in [("video",True),("video_begin",0)]:
            with self.assertRaises(RuntimeError):
                storyboard.verify(spec["plan"],[w[0],{**w[1],k:value},*w[2:]])
        d["audio"]="music.wav"
        with self.assertRaises(ValueError):
            segments.plan(d)
