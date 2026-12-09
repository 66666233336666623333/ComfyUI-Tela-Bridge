import hashlib
import json
import re
import sys
import unittest
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from prepare_example import prepare, read


class PublishedEvidence(unittest.TestCase):
    def test_patch_digest(self):
        self.assertEqual(hashlib.sha256((ROOT/"tela/bridge-v0.5.1.patch").read_bytes()).hexdigest(),
                         read("tela/manifest.json")["patch_sha256"])

    def test_graph_exports(self):
        for name, frames in (("quick",192),("four",617),("glass32",770),("hospital76",1824)):
            with self.subTest(name=name):
                ui, api, timing = prepare(name)
                self.assertEqual(timing["output"], frames)
                nodes={str(n["id"]):n for n in ui["nodes"]}
                self.assertEqual(set(nodes), set(api))
                self.assertEqual(nodes["19"]["widgets_values"],[api["19"]["inputs"]["timeline_data"]])
                self.assertEqual(sum(n["type"]=="VAEDecode" for n in nodes.values()),1)
                pairs={}
                for lid,src,slot,dest,i,typ in ui["links"]:
                    inp=nodes[str(dest)]["inputs"][i]
                    self.assertEqual(inp["link"],lid)
                    self.assertIn(lid,nodes[str(src)]["outputs"][slot]["links"])
                    pairs[str(dest),inp["name"]]=[str(src),slot]
                self.assertEqual(pairs,{(k,i):v for k,n in api.items() for i,v in n["inputs"].items() if isinstance(v,list)})
                if name in ("quick","four"):
                    self.assertEqual(api["8"]["inputs"]["samples"],["6",0])
                    continue
                d=ROOT/"research"/name
                self.assertEqual(timing,read(d/"timing.json"))
                self.assertEqual(timing["output"],read(d/"render.json")["native_output"]["frame_count"])
                self.assertEqual(api["8"]["inputs"]["samples"],["4",0])
                log=(d/"execution.log").read_text(encoding="utf8")
                actual=[tuple(map(int,m)) for m in re.findall(r"prefix video=(\d+) audio=(\d+)",log)]
                tick=lambda x:(40*x+12)//24
                expected=[]
                for r in timing["ranges"][1:]:
                    o=r["overlap"]
                    expected.append((o//17*5+2,tick(r["start"]+o)+tick(r["end"]-r["start"])-tick(r["end"])))
                self.assertEqual(actual,expected)
                self.assertEqual(log.count("cache=True"),2 if name=="glass32" else 0)

    def test_stored_measurements(self):
        a=ROOT/"research/glass32"
        b=ROOT/"research/hospital76"
        f=read(a/"final-checks.json")
        self.assertEqual(len({v["audio_hash"] for v in f.values()}),1)
        self.assertEqual(int(f["Tela-H3-AI-32s.mp4"]["streams"][0]["nb_frames"]),768)
        glass=read(a/"face-check.json")
        for item in glass.values():
            scores=[v for v in item["detail"].values() if v is not None]
            self.assertEqual(len(scores),item["frames"])
            self.assertAlmostEqual(median(scores),item["median"],places=4)
        # Keep the panel order used in the report. Drop a time from all three
        # series if any view lacks a usable face, including the two missed returns.
        panels=[glass[k]["detail"] for k in ("original","H3","face")]
        times=sorted(set.intersection(*(set(r) for r in panels)),key=float)
        shared=[t for t in times if all(r[t] is not None for r in panels)]
        self.assertEqual([t for t in times if t not in shared],["17.0","17.5"])
        for ids,count,expected in [
            (shared,35,(.0951,.0900,.7352)),
            ([k for k in shared if float(k)<=3.5],7,(.1258,.1324,.7184)),
            ([k for k in shared if float(k)>=17],28,(.0861,.08155,.7399)),
        ]:
            self.assertEqual(len(ids),count)
            for row,want in zip(panels,expected):
                self.assertAlmostEqual(median(row[t] for t in ids),want,places=5)
        self.assertEqual([r["25.0"] for r in panels],[.095,.1094,.7403])
        compare=read(b/"feature-comparison.json")
        self.assertEqual([compare["rows"][k][str(31*30)] for k in ("source","tela","composite")],
                         [-.02119,.55897,.78853])
        for group,ids in compare["groups"].items():
            rows=compare["rows"]
            matched=[str(i) for i in ids if all(str(i) in row for row in rows.values())]
            self.assertEqual(len(matched),compare["summary"][group]["matched"])
            if matched:
                for label,row in rows.items():
                    m=median([row[k] for k in matched])
                    self.assertAlmostEqual(m,compare["summary"][group][label]["median"],delta=.000051)
        stats=read(b/"preservation.json")
        self.assertEqual(stats["changed_samples_outside_face"],0)
        self.assertEqual(stats["altered"]+stats["unchanged"],stats["subtitle_frames_exact"])
        self.assertEqual(stats["subtitle_frames_exact"],2280)
        self.assertEqual((stats["altered"],stats["unchanged"]),(682,1598))
        self.assertEqual((stats["location_frames_exact"],stats["end_title_frames_exact"]),(210,180))
        self.assertEqual(stats["master_audio_sha256"],stats["original_audio_sha256"])
        title=read(b/"red-title.json")
        for k in ("120","250","400"):
            self.assertEqual(title["guide"][k][0][0]-title["tela"][k][0][0],111)
        self.assertEqual(title["guide"]["250"][0][:2],[1714,1824])
        self.assertEqual(title["tela"]["250"][0][:2],[1603,1734])
