"""Compare two new jobs on an already running engine. No synthetic render inputs."""
import json
from pathlib import Path
import sys

import torch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import protocol

from smoke_inputs import first_scene

url, cfg, ref = first_scene(root)
refs = [("ref", (ref.name, ref.read_bytes(), "image/png"))]
old = None
for _ in range(2):
    (x, a, av, positive), job = protocol.submit(url, cfg, refs, 1200, lambda _: None, lambda: None)
    now = dict(video=x["samples"], pcm=a["waveform"], **av, **protocol.condition_tensors(positive))
    if old is not None:
        assert job["engine_id"] == engine and job["weight_loads"] == loads
        for name, v in now.items():
            err = old[name].float() - v.float()
            print(name, "max_abs", err.abs().max().item(), "rms", err.square().mean().sqrt().item(), flush=True)
        assert all(torch.equal(now[k], v) for k, v in old.items()), "stages differ"
    old, engine, loads = now, job["engine_id"], job["weight_loads"]
