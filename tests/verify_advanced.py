"""Read-only verification of two logged Tela results, a saved ComfyUI video and optional forced sound."""
import argparse
import json
from pathlib import Path

import av
import numpy as np


def waveform(path):
    chunks = []
    with av.open(str(path)) as src:
        converter = av.AudioResampler(format="fltp", layout="mono", rate=16000)
        for frame in src.decode(audio=0):
            chunks.extend(f.to_ndarray().ravel() for f in converter.resample(frame))
        chunks.extend(f.to_ndarray().ravel() for f in converter.resample(None))
    return np.concatenate(chunks).astype("float64")


def verify(log, video, start, dual, windowed, reference):
    jobs = []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if "[Tela Bridge] " in line:
            mode, payload = line.split("[Tela Bridge] ", 1)[1].split(" ", 1)
            jobs.append((mode, json.loads(payload)))
    (gen, a), (ref, b) = jobs[start:start+2]
    assert (gen, ref) == ("generate", "refine")
    assert a["engine_id"] == b["engine_id"] and a["weight_loads"] == b["weight_loads"]
    assert a["video_decodes"] == b["video_decodes"] == 0
    assert a["loras"] == b["loras"] and len(a["loras"]) == (2 if dual else 1)
    assert "ref2v_turbo" in a["loras"][0]["name"] and all(x["weight"] == 1 for x in a["loras"])
    if dual:
        assert a["loras"][1]["name"] == "MMH3-RealismSlider-V1.safetensors"
    assert a["windows"] == b["windows"]
    count = (2 if dual else 4) if windowed else 1
    assert len(a["windows"]) == count
    assert a["frames"] == b["frames"] == 73 + (count - 1) * 51
    assert [(w["video_begin"], w["video_len"], w["audio_begin"], w["audio_len"])
            for w in a["windows"]] == [(15*i, 22, 85*i, 122) for i in range(count)]
    frames = []
    with av.open(str(video)) as src:
        track = src.streams.video[0]
        assert (track.width, track.height, track.average_rate) == (b["width"], b["height"], 24)
        for i, frame in enumerate(src.decode(video=0)):
            assert abs(float(frame.time) - i/24) < .001
            frames.append(frame.reformat(width=128, height=128, format="gray").to_ndarray())
    assert len(frames) == a["frames"]
    samples = waveform(video)
    assert np.isfinite(samples).all() and np.std(samples) > 1e-6
    assert abs(len(samples)/16000 - len(frames)/24) < .06
    y = np.stack(frames).astype("float32")
    delta = np.abs(np.diff(y, axis=0)).mean(axis=(1, 2))
    assert y.std(axis=(1, 2)).min() > 1 and delta.mean() > .01
    out = dict(file=video.name, frames=len(frames), size=b["size"], fps=24,
               engine_id=a["engine_id"], weight_loads=b["weight_loads"], video_decodes=b["video_decodes"],
               latents_s=[a["elapsed_s"], b["elapsed_s"]], windows=a["windows"], loras=a["loras"],
               audio_s=round(len(samples)/16000, 5), mean_delta=round(float(delta.mean()), 3),
               max_delta=round(float(delta.max()), 3), max_delta_frame=int(delta.argmax()+1))
    if reference:
        src = waveform(reference)
        n = min(len(samples), len(src))
        corr = float(np.corrcoef(src[:n], samples[:n])[0, 1])
        out["audio_correlation"] = round(corr, 5)
        assert corr > .95, corr
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("video", type=Path)
    p.add_argument("start", type=int, help="zero-based index of Generate in the specified log")
    p.add_argument("--dual", action="store_true")
    p.add_argument("--windowed", action="store_true")
    p.add_argument("--reference", type=Path)
    print(json.dumps(verify(**vars(p.parse_args())), indent=2))
