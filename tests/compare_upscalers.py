"""Submit a real H3 latent to both LBH nodes and both switch positions, then compare tensors."""
import argparse
import copy
import json
from pathlib import Path
import sys
import time

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import presets
import upscale


def graph():
    original = {}
    for kind in ("2D","3D"):
        options = dict(latent=["4",0], mode="scale by multiplier", align=32, force_unload=True,
                       model_name=f"minimax_h3_latent_upscaler_{kind.lower()}_conv_v1_bf16.safetensors",
                       device="cuda", precision="bf16")
        if kind == "2D":
            options.update(sharpness=1, temporal_chunking="chunked")
            options["temporal_chunking.chunk_frames"] = 32
        else:
            options["enable_temporal_chunking"] = True
        original[kind] = dict(class_type=upscale.ORIGINAL[kind], inputs=options)
    template = json.loads((ROOT / "tools/Tela-H3.api.json").read_bytes())
    nodes = {i: template[i] for i in ("2", "3", "4", "19")}
    nodes["4"]["inputs"]["resolution"] = presets.label_for(480, 832)
    for index, kind in enumerate(("2D", "3D")):
        direct = original[kind]
        switch = copy.deepcopy(template["5"])
        switch["inputs"]["use_3d"] = kind == "3D"
        direct["inputs"]["mode.scale"] = switch["inputs"]["scale"] = 1.25
        for offset, (tag, node) in enumerate((("original", direct), ("bridge", switch))):
            key = str(20 + index * 2 + offset)
            nodes[key] = node
            nodes[str(int(key) + 10)] = dict(class_type="SaveLatent", inputs={
                "samples": [key, 0], "filename_prefix": f"latents/TelaTest/{kind}-{tag}"})
    return nodes


def submit(url):
    session = requests.Session()
    session.trust_env = False
    queue = session.get(url + "/queue", timeout=10).json()
    if queue["queue_running"] or queue["queue_pending"]:
        raise RuntimeError("Wait for an empty ComfyUI queue")
    response = session.post(url + "/prompt", json={"prompt": graph()}, timeout=30)
    if not response.ok:
        raise RuntimeError(response.text[:1500])
    job_id = response.json()["prompt_id"]
    print(job_id, flush=True)
    for _ in range(600):
        history = session.get(f"{url}/history/{job_id}", timeout=15).json()
        if job_id in history:
            job = history[job_id]
            if job["status"]["status_str"] != "success":
                raise RuntimeError(str(job["status"])[:1500])
            return job["outputs"]
        time.sleep(3)
    raise TimeoutError(job_id)


def verify(outputs, folder):
    import torch
    from safetensors.torch import load_file

    def read(key):
        entry = outputs[str(key)]["latents"][0]
        path = (folder / entry["subfolder"] / entry["filename"]).resolve()
        assert path.is_relative_to(folder.resolve())
        return load_file(path)["latent_tensor"]

    for kind, key in (("2D", 30), ("3D", 32)):
        direct, bridge = read(key), read(key + 1)
        assert direct.dtype == bridge.dtype
        assert direct.shape == bridge.shape == (1, 24, 22, 64, 38)
        assert torch.isfinite(bridge).all() and bridge.float().std() > 0
        diff = (direct.float() - bridge.float()).abs()
        print(kind, list(bridge.shape), bridge.dtype, "max_abs", diff.max().item(), "mean_abs", diff.mean().item())
        torch.testing.assert_close(direct, bridge, rtol=0, atol=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Local ComfyUI URL")
    parser.add_argument("output", type=Path, help="ComfyUI output directory")
    args = parser.parse_args()
    verify(submit(args.url.rstrip("/")), args.output)
