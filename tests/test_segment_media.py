import json
from pathlib import Path
import sys
import unittest
import tempfile
import wave
import av

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import segments


class Media(unittest.TestCase):
    def test_track_range(self):
        d=json.loads(segments.DEFAULT)
        d.update(count=1, audio="test.wav")
        d["scenes"][0]["prompt"]="test"
        with tempfile.TemporaryDirectory() as tmp:
            for seconds in (1,2,15,16):
                with wave.open(str(Path(tmp)/"test.wav"),"wb") as f:
                    f.setparams((1,2,32000,0,"NONE",""))
                    f.writeframes(b"\0"*seconds*64000)
                if seconds in (1,16):
                    with self.assertRaises(ValueError):
                        segments.inspect_data(d,tmp)
                else:
                    self.assertEqual(segments.inspect_data(d,tmp)["output"],141)

    def test_integrated_workflow(self):
        path=ROOT/"workflows/Tela-H3"
        api=json.loads((ROOT/"tools/Tela-H3.api.json").read_bytes())
        g=json.loads(path.with_suffix(".json").read_bytes())
        nodes={str(n["id"]):n for n in g["nodes"]}
        self.assertEqual(nodes.keys(),api.keys())
        self.assertFalse(set(nodes) & {"1","12","13"})
        self.assertEqual(api["4"]["inputs"]["story"],["19",0])
        raw=api["19"]["inputs"]["timeline_data"]
        self.assertEqual(nodes["19"]["widgets_values"],[raw])
        item=segments.plan(segments.parse(raw))
        self.assertEqual(len(item["files"]),2)
        self.assertEqual([b["pictures"] for b in item["plan"]],[[1,2],[1]])
        self.assertEqual(item["timing"]["output"],192)
        edges={}
        for lid,src,pin,dst,slot,kind in g["links"]:
            a,b=nodes[str(src)]["outputs"][pin],nodes[str(dst)]["inputs"][slot]
            self.assertIn(lid,a["links"])
            self.assertEqual(lid,b["link"])
            self.assertIn(b["type"],[kind,"*"])
            edges[str(dst),b["name"]]=[str(src),pin]
        self.assertEqual(edges,{(k,i):v for k,n in api.items() for i,v in n["inputs"].items() if isinstance(v,list)})
