"""Build an offline graph. Does not read credentials, contact ComfyUI, submit a job, or overwrite a file."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import segments


def read(path):
    return json.loads((ROOT / path).read_bytes())


def prepare(name):
    graph = read("tools/Tela-H3.api.json")
    ui = read("workflows/Tela-H3.json")
    if name in ("glass32", "hospital76"):
        evidence = ROOT / "research" / name
        timeline = read(evidence / "timeline.json")
        settings = read(evidence / "render.json")
        graph["4"]["inputs"] = settings["generate"]
        graph["8"]["inputs"]["samples"] = settings["decode_source"]
        for key in ("5", "6", "16"):
            del graph[key]
        ui["nodes"] = [n for n in ui["nodes"] if str(n["id"]) in graph]
        ui["links"] = [e for e in ui["links"] if str(e[1]) in graph and str(e[3]) in graph]
        ui["links"].append([8, 4, 0, 8, 0, "LATENT"])
    else:
        timeline = read("examples/four-scene.timeline.json")
        graph["4"]["inputs"]["resolution"] = "Tela 0.38 MP · 832×480 · ≈16:9（26:15）"
        if name == "quick":
            timeline.update(count=2, segment_frames=107, overlap_frames=22, scenes=timeline["scenes"][:2])
            graph["5"]["inputs"]["scale"] = 1.25
    plan = segments.plan(timeline)["timing"]
    raw = json.dumps(timeline, ensure_ascii=False, separators=(",", ":"))
    graph["19"]["inputs"]["timeline_data"] = raw
    graph["10"]["inputs"]["filename_prefix"] = "video/Tela-Bridge/" + name
    nodes = {str(n["id"]): n for n in ui["nodes"]}
    for node in nodes.values():
        for slot, data in enumerate(node.get("outputs", [])):
            data["links"] = [e[0] for e in ui["links"] if e[1:3] == [node["id"], slot]]
    for key, indexes in {"4": {0: "resolution", 1: "seed", 3: "steps"}, "5": {1: "scale"},
                         "19": {0: "timeline_data"}, "10": {0: "filename_prefix"}}.items():
        if key in nodes:
            for i, field in indexes.items():
                nodes[key]["widgets_values"][i] = graph[key]["inputs"][field]
    return ui, graph, plan


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["quick", "four", "glass32", "hospital76"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--api", action="store_true", help="Export the API graph instead of a draggable UI graph")
    a = parser.parse_args()
    ui, graph, plan = prepare(a.case)
    with a.out.open("x", encoding="utf-8") as f:
        json.dump(graph if a.api else ui, f, ensure_ascii=False, indent=2)
    print(plan["report"])
