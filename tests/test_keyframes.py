import sys
import json
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog
import segments
import storyboard
import timing


def sample():
    d = json.loads(segments.DEFAULT)
    d.update(control_mode="keyframes", segment_frames=107, overlap_frames=22)
    for row in d["scenes"]:
        row.update(prompt="motion <Picture 1>", images=["ignored.png"])
    d["scenes"][0].update(first_frame="a.png", last_frame="b.png", video="ignored.mp4")
    d["scenes"][1].update(first_frame="c.png", last_frame="a.png")
    d["audio"]="ignored.wav"
    return d


class TimelineFrames(unittest.TestCase):
    def test_direct_graphs(self):
        name = "Tela-H3"
        folder = Path(__file__).resolve().parents[1] / "workflows"
        api = json.loads((folder.parent/"tools"/(name+".api.json")).read_bytes())
        graph = json.loads((folder/(name+".json")).read_bytes())
        nodes = {str(row["id"]):row for row in graph["nodes"]}
        self.assertEqual(nodes.keys(),api.keys())
        self.assertNotIn("TelaBridgeFinish",[n["type"] for n in nodes.values()])
        self.assertEqual(api["9"]["inputs"]["audio"],["4",1])
        self.assertEqual(api["9"]["inputs"]["images"],["8",0])
        self.assertEqual(api["19"]["inputs"]["model_info"],["2",1])
        self.assertEqual(api["19"]["inputs"]["timeline_data"],nodes["19"]["widgets_values"][0])
        self.assertEqual(nodes["4"]["widgets_values"][3:5],
                         [api["4"]["inputs"]["steps"],api["4"]["inputs"]["cfg"]])
        self.assertEqual(nodes["2"]["widgets_values"][1], api["2"]["inputs"]["model"])
        edges = {}
        for lid,src,port,dst,slot,kind in graph["links"]:
            pin, target = nodes[str(src)]["outputs"][port], nodes[str(dst)]["inputs"][slot]
            self.assertEqual((target["link"],pin["type"]), (lid,kind))
            self.assertIn(target["type"], (kind, "*"))
            self.assertIn(lid,pin["links"])
            edges[str(dst),target["name"]] = [str(src),port]
        self.assertEqual(edges,{(key,i):v for key,n in api.items() for i,v in n["inputs"].items()
                                if isinstance(v,list)})

    def test_roles_receipts_and_ref_isolation(self):
        spec = segments.plan(sample())
        self.assertEqual(spec["files"],[(x+".png","image") for x in "abc"])
        self.assertEqual(spec["roles"],["keyframe"]*3)
        a,b = spec["plan"]
        self.assertEqual(a["first_frame"],dict(picture=1,frame=0))
        self.assertEqual(a["last_frame"],dict(picture=2,frame=106))
        self.assertEqual(b["first_frame"],dict(picture=3,frame=85))
        self.assertEqual(b["last_frame"],dict(picture=1,frame=191))
        self.assertTrue(all(not beat["pictures"] for beat in (a,b)))
        rows = [dict(video_begin=start,video_len=32,text_rows=20,image_rows=150,pictures=[],keyframe_indices=indices)
                for start,indices in [(0,[0,85,106]),(25,[85,106,191])]]
        storyboard.verify(spec["plan"],rows)
        rows[0]["keyframe_indices"].remove(85)
        with self.assertRaises(RuntimeError):
            storyboard.verify(spec["plan"],rows)

    def test_single_and_sparse(self):
        d=sample()
        d["count"]=1
        self.assertEqual(segments.plan(d)["roles"],["first_frame","last_frame"])
        d["scenes"][0]["first_frame"]=None
        self.assertEqual(segments.plan(d)["roles"],["last_frame"])
        d["scenes"][0].update(prompt="text only",last_frame=None)
        self.assertFalse(segments.plan(d)["files"])
        for invalid in ("<Video 1>", "<Picture 1>", "<Audio 1>"):
            d["scenes"][0]["prompt"]=invalid
            with self.assertRaises(ValueError):
                segments.plan(d)
        with self.assertRaises(ValueError):
            segments.plan(segments.patch(sample(),{"scenes":{"1":{"first_frame":"../bad.png"}}}))

    def test_logical_positions_survive_split(self):
        d=segments.patch(sample(), {"scenes":{"2":{"frames":345,"overlap_frames":39}}})
        item=segments.plan(d)
        self.assertGreater(len(item["plan"]),2)
        for beat in item["plan"][1:]:
            self.assertEqual(beat["first_frame"]["frame"],68)
            self.assertEqual(beat["last_frame"]["frame"],412)
        d["scenes"][1]["last_frame"]=None
        d["scenes"][1]["first_frame"]={"path":"c.png","enabled":False}
        d["scenes"][1]["prompt"]="plain"
        self.assertEqual(len(segments.plan(d)["files"]),2)

    def test_model_guard(self):
        catalog.check_story("x-fl2va",True,[])
        catalog.check_story("x-ref2va",True,[])
        for name, keyed, loras in [("x-fl2va",False,[]),("x-fl2va",True,[{"name":"ref2v_turbo"}]),
                                    ("x-ref2va",False,[{"name":"fl2v_turbo"}])]:
            with self.assertRaises(ValueError):
                catalog.check_story(name,keyed,loras)

    def test_conflicting_slots(self):
        d=sample()
        d["scenes"][1]["first_frame"] = "c.png"
        d["scenes"][1]["last_frame"] = {"path":"a.png","enabled":False}
        d["scenes"][1]["prompt"] = "two <Picture 2>"
        with self.assertRaises(ValueError):
            segments.plan(d)
        d["scenes"][1]["prompt"] = "one <Picture 1>"
        self.assertEqual(segments.plan(d)["roles"], ["keyframe"]*3)
        d["control_mode"]="references"
        with self.assertRaisesRegex(ValueError,"音频"):
            segments.plan(d)

    def test_pcm(self):
        import torch
        for n in (100,300000):
            x = dict(sample_rate=32000, waveform=torch.ones(1,2,n))
            y = timing.align_audio(x,107)["waveform"]
            self.assertEqual(y.shape[-1],142667)
            self.assertTrue(y[...,:n].all())
            self.assertFalse(y[...,n:].any())
