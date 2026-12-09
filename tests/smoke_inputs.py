"""One-window native test derived from the active workflow, without a UI-only node."""
import json
import sys


def first_scene(root):
    sys.path.insert(0, str(root))
    import presets
    api = json.loads((root / "tools/Tela-H3.api.json").read_bytes())
    scene = json.loads(api["19"]["inputs"]["timeline_data"])
    row = scene["scenes"][0]
    model = api["2"]["inputs"]
    stack = api["3"]["inputs"]
    settings = api["4"]["inputs"]
    width, height = presets.resolve(settings["resolution"])
    cfg = dict(width=width, height=height, frames=scene["segment_frames"], model=model["model"],
               prompt=scene["common_prompt"]+"\n\n"+row["prompt"], negative_prompt="",
               audio=settings["audio_mode"], steps=settings["steps"], cfg=settings["cfg"],
               seed=settings["seed"], sampler=settings["sampler"],
               loras=[dict(name=stack["name_1"], weight=stack["weight_1"])])
    return model["server_url"], cfg, root.parent / "Comfyui/input" / row["images"][0]
