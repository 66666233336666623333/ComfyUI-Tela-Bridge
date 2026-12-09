"""Contract between the only user graph, its API export, and the active node registry."""
import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog
import segments


class Workflow(unittest.TestCase):
    def test_only_active_types(self):
        tree = ast.parse((ROOT/"nodes_bridge.py").read_text(encoding="utf8"))
        registry = next(row.value for row in tree.body if isinstance(row,ast.Assign)
                        and getattr(row.targets[0],"id","")=="NODE_CLASS_MAPPINGS")
        names = {key.value for key in registry.keys}
        self.assertEqual([p.name for p in (ROOT/"workflows").rglob("*.json")],["Tela-H3.json"])
        graph = json.loads((ROOT/"workflows/Tela-H3.json").read_bytes())
        types = {n["type"] for n in graph["nodes"] if n["type"].startswith("TelaBridge")}
        self.assertEqual(names,types | {"TelaBridgePromptOutput","TelaBridgeCheck","TelaBridgeFree"})
        self.assertEqual(len(names),9)
        self.assertEqual([n["type"] for n in graph["nodes"]].count("VAEDecode"),1)
        editor = next(n for n in graph["nodes"] if n["id"]==19)
        self.assertEqual([p["name"] for p in editor["inputs"]],["model_info"])

    def test_switch_same_prompts(self):
        api = json.loads((ROOT/"tools/Tela-H3.api.json").read_bytes())
        d = json.loads(api["19"]["inputs"]["timeline_data"])
        self.assertEqual(d["control_mode"],"references")
        self.assertEqual(segments.plan(d)["timing"]["output"],192)
        self.assertEqual(api["4"]["inputs"]["steps"],8)
        self.assertTrue(api["3"]["inputs"]["enabled_1"])
        self.assertEqual(api["6"]["inputs"]["context"],["4",2])
        self.assertNotIn("positive",api["6"]["inputs"])
        catalog.check_story(api["2"]["inputs"]["model"],False,[{"name":api["3"]["inputs"]["name_1"]}])
        d["control_mode"]="keyframes"
        frames = segments.plan(d)
        self.assertEqual(frames["roles"],["keyframe"])
        self.assertEqual(frames["plan"][0]["first_frame"]["frame"],0)
        self.assertEqual(frames["plan"][1]["last_frame"]["frame"],191)
        self.assertTrue(all(not item["pictures"] for item in frames["plan"]))
