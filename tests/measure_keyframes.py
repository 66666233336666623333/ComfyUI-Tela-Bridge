"""Compare decoded frames with the requested images. This is not a quality threshold."""
import argparse
import json
from pathlib import Path
import sys

import av
import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import segments


def measure(graph, video, inputs):
    api = json.loads(graph.read_bytes())
    editor = api[api["4"]["inputs"]["story"][0]]
    data = json.loads(editor["inputs"]["timeline_data"])
    if data.get("control_mode") != "keyframes":
        raise ValueError("Expected a keyframe timeline")
    plan = segments.plan(data)
    with av.open(str(video)) as stream:
        track = stream.streams.video[0]
        size = (track.width // 8, track.height // 8)
        anchors = {}
        for beat in plan["plan"]:
            for role in ("first_frame", "last_frame"):
                if role not in beat:
                    continue
                key = beat[role]
                pos = key["frame"]
                if pos in anchors:
                    continue
                path, kind = plan["files"][key["picture"] - 1]
                with Image.open(segments.resolve(inputs, path, kind)) as source:
                    rgb = source.convert("RGB")
                    # Tela stretches opening images and center-crops closing images.
                    mode = Image.Resampling.LANCZOS
                    ref = rgb.resize(size, mode) if role == "first_frame" else ImageOps.fit(rgb, size, method=mode)
                    anchors[pos] = (role, np.asarray(ref, dtype=np.float32))
        if not anchors:
            raise ValueError("No enabled anchor images")
        diffs = {pos: [] for pos in anchors}
        for frame in stream.decode(video=0):
            scaled = frame.to_image().resize(size, Image.Resampling.LANCZOS)
            actual = np.asarray(scaled, dtype=np.float32)
            for pos, (_, ref) in anchors.items():
                diffs[pos].append(float(np.abs(ref - actual).mean()))
    if len(next(iter(diffs.values()))) != plan["timing"]["output"]:
        raise ValueError("Decoded frame count differs from the timeline")
    return {pos: dict(role=anchors[pos][0], rgb_mae_255=round(values[pos], 2),
                      median_across_video=round(float(np.median(values)), 2))
            for pos, values in sorted(diffs.items())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("graph", "video", "inputs"):
        parser.add_argument(key, type=Path)
    print(json.dumps(measure(**vars(parser.parse_args())), indent=2))
