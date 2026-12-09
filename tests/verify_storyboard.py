"""Verify a saved storyboard against Generate/Refine receipts and the delivered video."""
import argparse
import json
from pathlib import Path

from verify_timed import verify
import storyboard
import segments
import timeline


def check(graph, log, video, start):
    report = verify(graph, log, video, start)
    config = json.loads(graph.read_bytes())
    story_id = config["4"]["inputs"]["story"][0]
    if config[story_id]["class_type"] == "TelaBridgeTimeline":
        data = json.loads(config[story_id]["inputs"]["timeline_data"])
        if data.get("media_mode") == "files":
            plan = segments.plan(data)["plan"]
        else:
            plan = timeline.expand(timeline.layout(data), data["scenes"][:data["count"]])
        if len(plan) == 1:
            return report
    else:
        scene = config[story_id]["inputs"]["scenes"][0]
        plan = []
        while scene:
            fields = config[scene]["inputs"]
            plan.append({"pictures": [n for n in range(1, 10) if fields[f"picture_{n}"]]})
            scene = fields.get("previous", [None])[0]
        plan.reverse()
    receipts = [json.loads(line.split(" ", 3)[3]) for line in log.read_text(encoding="utf8", errors="replace").splitlines()
                if line.startswith("[Tela Bridge] ")]
    stages = receipts[start:start+2]
    for row in stages:
        assert not row["reused_conditioning"]
        storyboard.verify(plan, row["windows"])
    for a, b in zip(*(stage["windows"] for stage in stages)):
        for key in ("video_begin", "video_len", "audio_begin", "audio_len", "pictures"):
            assert a[key] == b[key], (key, a, b)
    report["conditioning"] = [stage["windows"] for stage in stages]
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("graph", "log", "video"):
        cli.add_argument(key, type=Path)
    cli.add_argument("start", type=int, help="Zero-based index of the Generate receipt")
    print(json.dumps(check(**vars(cli.parse_args())), ensure_ascii=False, indent=2))
