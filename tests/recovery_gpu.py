"""Run manually against an idle bridge, using the bundled Scene 4 graph."""
import json
import time
from pathlib import Path

import requests

root = Path(__file__).resolve().parents[1]
from smoke_inputs import first_scene

url, cfg, ref = first_scene(root)
files = [("config", (None, json.dumps(cfg), "application/json")), ("ref", (ref.name, ref.read_bytes(), "image/png"))]


def get(path):
    r = requests.get(url + path, timeout=15)
    r.raise_for_status()
    return r.json()


status = get("/h3/status")
assert status["latent_protocol"] == 1 and not status["jobs_in_progress"] and not status["jobs_queued"]
assert requests.post(url + "/h3/refine", files=files, timeout=15).status_code == 400
r = requests.post(url + "/h3/generate", files=files, timeout=30)
r.raise_for_status()
path = "/v1/videos/" + r.json()["id"]
try:
    end = time.monotonic() + 240
    while time.monotonic() < end:
        job = get(path)
        if job["progress"] >= 12:
            break
        assert job["status"] in {"queued", "in_progress"}, job
        time.sleep(.2)
    assert job["status"] == "in_progress" and job["progress"] >= 12
    assert requests.delete(url + path, timeout=15).status_code == 202
    while time.monotonic() < end:
        job = get(path)
        if job["status"] == "failed":
            break
        time.sleep(.25)
    assert "cancelled" in job["error"]["message"], job
    print(job["id"], job["error"]["message"], flush=True)
finally:
    requests.delete(url + path, timeout=15)
assert requests.get(url + path, timeout=15).status_code == 404
assert get("/h3/status")["engine_id"] == status["engine_id"]
print("Rejected empty refine, cancelled a running render, cleaned up its record and retained the engine.")
