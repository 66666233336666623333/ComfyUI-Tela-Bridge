"""Verify one timed ComfyUI run from its saved graph, two server receipts and final MP4."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import sys

import av

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import timing
import timeline
import presets


def verify(graph, log, video, start):
    cfg = json.loads(graph.read_text(encoding="utf8"))
    rows = []
    for line in log.read_text(encoding="utf8", errors="replace").splitlines():
        if line.startswith("[Tela Bridge] "):
            stage, payload = line[len("[Tela Bridge] "):].split(" ", 1)
            rows.append((stage, json.loads(payload)))
    (gen, a), (ref, b) = rows[start:start+2]
    if "story" in cfg["4"]["inputs"] and cfg[cfg["4"]["inputs"]["story"][0]]["class_type"] == "TelaBridgeTimeline":
        editor = cfg[cfg["4"]["inputs"]["story"][0]]
        plan = timeline.layout(json.loads(editor["inputs"]["timeline_data"]))
    else:
        plan = timing.plan(**cfg["11"]["inputs"])
    model = cfg["2"]["inputs"]["model"]
    assert (gen, ref) == ("generate", "refine")
    assert a["status"] == b["status"] == "completed"
    assert a["engine_id"] == b["engine_id"] and a["weight_loads"] == b["weight_loads"]
    assert a["model"] == b["model"] == model
    assert a["frames"] == b["frames"] == plan["frames"]
    if cfg["4"]["class_type"] == "TelaBridgeStoryGenerate" and plan["window_count"] != 1:
        # Image and text row counts depend on the stage's spatial resolution.
        def schedule(row):
            return [{k: v for k, v in window.items() if k not in ("text_rows", "image_rows")}
                    for window in row["windows"]]
        assert schedule(a) == schedule(b)
    else:
        assert a["windows"] == b["windows"]
    if plan["window_count"] not in (None, 1):
        assert len(a["windows"]) == plan["window_count"]
    assert a["video_decodes"] == b["video_decodes"] == 0
    if cfg["5"]["class_type"] == "TelaBridgeUpscale":
        width, height = presets.resolve(cfg["4"]["inputs"]["resolution"])
        assert (a["width"], a["height"]) == (width, height)
        scale = cfg["5"]["inputs"]["scale"]
        assert (b["width"], b["height"]) == tuple(round(n * scale / 32) * 32 for n in (width, height))
    with av.open(str(video)) as f:
        v, sound = f.streams.video[0], f.streams.audio[0]
        assert (v.width, v.height, v.average_rate) == (b["width"], b["height"], 24)
        assert v.duration * v.time_base == Fraction(plan["output"], 24)
        seconds = sound.duration * sound.time_base
        assert abs(seconds - Fraction(plan["output"], 24)) <= Fraction(1, sound.rate)
        count = 0
        for frame in f.decode(video=0):
            assert frame.pts * frame.time_base == Fraction(count, 24)
            count += 1
        assert count == plan["output"]
    return dict(file=video.name, model=model, frames=count, native=plan["frames"], size=b["size"],
                video_seconds=count/24, audio_seconds=float(seconds), windows=len(a["windows"]),
                engine_id=a["engine_id"], weight_loads=b["weight_loads"], video_decodes=0,
                elapsed_s=[a["elapsed_s"],b["elapsed_s"]])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("graph", type=Path)
    cli.add_argument("log", type=Path)
    cli.add_argument("video", type=Path)
    cli.add_argument("start", type=int, help="Index of the Generate receipt, starting at zero")
    print(json.dumps(verify(**vars(cli.parse_args())), ensure_ascii=False, indent=2))
