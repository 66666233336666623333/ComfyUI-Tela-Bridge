import json
import logging
from pathlib import Path
from urllib.parse import urlsplit

import folder_paths

import comfy.model_management as mm
from comfy.utils import ProgressBar
import requests

from .prompt_output import PromptOutput
from . import catalog, continuation, controls, media, presets, protocol, segments, timeline, timing, upscale

URL = ("STRING", {"default": "http://127.0.0.1:8765"})
MODEL = ("TELA_BRIDGE",)
LORA = "minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors"
SEED = ("INT", {"default": 42, "min": 0, "max": 0xffffffffffffffff, "control_after_generate": True})
CFG = ("FLOAT", {"default": 1., "min": 0., "max": 30., "step": .1})
CATEGORY = "Tela Bridge/H3"


def call(server, config, refs, **kwargs):
    bar = ProgressBar(100)
    return protocol.submit(server["url"], config, refs, server["timeout"], bar.update_absolute,
                           mm.throw_exception_if_processing_interrupted, **kwargs)


class Check:
    CATEGORY, FUNCTION, RETURN_TYPES, OUTPUT_NODE = CATEGORY, "run", ("STRING",), True

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"server_url": URL}}

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def run(self, server_url):
        info = protocol.status(server_url)
        layouts = local_catalog(server_url)
        info["h3_models"] = {m["id"]: layouts.get(m["id"], ("服务端列出，需核验布局", ""))
                             for m in protocol.models(server_url) if m.get("family") == "h3"}
        text = json.dumps(info, ensure_ascii=False, indent=2)
        return {"ui": {"text": [text]}, "result": (text,)}


def local_catalog(url):
    if urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1"):
        return catalog.local_models(folder_paths.models_dir)
    return {}


class Configure:
    CATEGORY, FUNCTION, RETURN_TYPES = CATEGORY, "run", (*MODEL, "TELA_MODEL_INFO")
    RETURN_NAMES = ("server", "model_info")

    @classmethod
    def INPUT_TYPES(cls):
        layouts = catalog.local_models(folder_paths.models_dir)
        choices = ["default"] + sorted((k for k, (fmt, _) in layouts.items() if fmt), key=str.lower)
        return {"required": {"server_url": URL,
                             "model": (choices, {"tooltip": "本机 H3 DiT。default 使用 Tela 启动模型。"}),
                             "timeout_s": ("INT", {"default": 1800, "min": 30, "max": 86400})},
                "optional": {"remote_model": ("STRING", {"default": "", "advanced": True,
                                 "tooltip": "异机独有的模型文件名，留空使用上方选择。"})}}

    @classmethod
    def IS_CHANGED(cls, server_url, **kwargs):
        return protocol.status(server_url)["engine_id"]

    def run(self, server_url, model, timeout_s, remote_model=""):
        url = server_url.strip().rstrip("/")
        name = remote_model.strip() or model.strip()
        selected = catalog.check_selected(protocol.status(url), name, protocol.models(url))
        layout = local_catalog(url).get(selected)
        if layout and not layout[0]:
            raise ValueError(f"{selected}：{layout[1]}")
        return dict(url=url, model=selected, timeout=timeout_s, loras=[]), selected


class LoRAStack:
    CATEGORY, FUNCTION, RETURN_TYPES = CATEGORY, "run", MODEL

    @classmethod
    def INPUT_TYPES(cls):
        local = Path(__file__).resolve().parents[1] / "Tela-runtime" / "models" / "loras"
        files = {p.name for p in local.glob("*.safetensors")}
        files.update(f for f in folder_paths.get_filename_list("loras")
                     if f.lower().endswith(".safetensors") and Path(f).name == f)
        names = ["None", *sorted(files, key=str.lower)]
        fields = {"server": MODEL}
        for i in range(1, 5):
            turbo = i == 1 and LORA in files
            fields[f"enabled_{i}"] = ("BOOLEAN", {"default": turbo})
            fields[f"name_{i}"] = (names, {"default": LORA if turbo else "None"})
            fields[f"weight_{i}"] = ("FLOAT", {"default": 1., "min": -10., "max": 10., "step": .05})
        return {"required": fields}

    def run(self, server, **values):
        return (controls.stack(server, [(values[f"enabled_{i}"], values[f"name_{i}"], values[f"weight_{i}"])
                                        for i in range(1, 5)]),)


class Timeline:
    CATEGORY, FUNCTION = CATEGORY, "run"
    RETURN_TYPES, RETURN_NAMES = ("TELA_STORY", "STRING", "STRING"), ("story", "时间明细", "选图明细")

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"timeline_data": ("STRING", {"default": segments.DEFAULT, "dynamicPrompts": False}),
                             "model_info": ("TELA_MODEL_INFO",)}}

    @classmethod
    def VALIDATE_INPUTS(cls, timeline_data):
        try:
            data = segments.parse(timeline_data)
            if data.get("media_mode") != "files" or "segment_frames" not in data:
                raise ValueError("请打开 Tela-H3，使用内置分段素材与帧档")
            segments.inspect_data(data, folder_paths.get_input_directory())
        except (ValueError, OSError, TypeError) as exc:
            return str(exc)
        return True

    @classmethod
    def IS_CHANGED(cls, timeline_data, **kwargs):
        d = segments.parse(timeline_data)
        root = folder_paths.get_input_directory()
        files = segments.plan(d)["files"]
        return tuple((name, segments.resolve(root, name, kind).stat().st_mtime_ns) for name, kind in files)

    def run(self, timeline_data, model_info):
        d = segments.parse(timeline_data)
        keyed = d.get("control_mode") == "keyframes"
        catalog.check_story(model_info, keyed, [])
        item = segments.plan(d)
        p = item["timing"]
        if "parts" in item:
            return dict(timing=p, plan=item["plan"], references=(), keyframes=False, parts=item["parts"],
                        model_info=model_info), timeline.report(p), item["mapping"]
        refs = media.timeline_refs(item, folder_paths.get_input_directory())
        return dict(timing=p, plan=item["plan"], references=refs, keyframes=keyed,
                    model_info=model_info), timeline.report(p), item["mapping"]


def scene_refs(part):
    refs = media.timeline_refs(part, folder_paths.get_input_directory())
    media.validate(refs, "generate")
    return refs


class StoryGenerate:
    CATEGORY, FUNCTION = CATEGORY, "run"
    RETURN_TYPES = ("LATENT", "AUDIO", "TELA_H3_CONTEXT", "LATENT", "CONDITIONING")
    RETURN_NAMES = ("video", "audio", "context", "audio_latent", "positive")

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "server": MODEL, "resolution": (list(presets.SIZES), {
                "default": presets.label_for(736, 1024),
                "tooltip": "一采宽×高，均对齐 32 像素。二采尺寸由放大倍率决定。"}),
            "seed": SEED, "steps": ("INT", {"default": 8, "min": 1, "max": 200}),
            "cfg": CFG, "sampler": (["lcm", "euler", "piflow"],),
            "audio_mode": (["generate", "forced"],), "story": ("TELA_STORY",)}}

    @classmethod
    def IS_CHANGED(cls, server=None, **kwargs):
        return protocol.status(server["url"])["engine_id"] if isinstance(server, dict) else float("nan")

    def run(self, server, story, resolution, seed, steps, cfg, sampler, audio_mode):
        keyed = story.get("keyframes", False)
        if story.get("model_info") and story["model_info"] != server["model"]:
            raise ValueError("时间轴与生成节点须连接同一个模型")
        catalog.check_story(server["model"], keyed, server["loras"])
        capabilities = protocol.status(server["url"])
        if capabilities.get("window_plan") != 1:
            raise RuntimeError("当前 Tela 服务不支持逐窗选图，请启动带 window_plan 的新版桥接服务")
        plan = story["plan"]
        if keyed and len(plan) > 1 and story["references"] and capabilities.get("timeline_keyframes") != 1:
            raise RuntimeError("此 Tela 服务未启用分段首尾帧，请更新 Bridge 服务端")
        if not capabilities.get("timeline_v2") and any(
                "start_frame" in row or row.get("video") or max(row["pictures"], default=0)>9 for row in plan):
            raise RuntimeError("请更新 Tela 至支持 timeline_v2 的版本，当前版本无法执行此时间轴")
        schedule = story["timing"]
        refs = story["references"]
        if keyed and (audio_mode != "generate" or any(k not in ("keyframe","first_frame","last_frame") for k,_ in refs)):
            raise ValueError("首尾帧模式不允许普通参考图、视频或音频，请选择 generate")
        width, height = presets.resolve(resolution)
        config = dict(prompt=plan[0]["prompt"], negative_prompt="", width=width, height=height,
                      frames=schedule["frames"], seed=seed, steps=steps, cfg=cfg, sampler=sampler,
                      audio=audio_mode, model=server["model"], loras=server["loras"], **schedule["windows"])
        if "parts" in story:
            if capabilities.get("av_prefix") != 1:
                raise RuntimeError("此服务器不支持音视频前缀接续，请启动 D2-C 版本")
            return continuation.generate(server, story, config, capabilities["engine_id"], call,
                                         scene_refs, mm.throw_exception_if_processing_interrupted)
        if len(plan) > 1:
            config["window_plan"] = plan
        media.validate(refs, audio_mode, config["window_frames"])
        controls.check_cfg(config, config["frames"], cfg)
        (video, pcm, av, positive), job = call(server, config, refs)
        context = dict(server=server, config=config, refs=refs, av=av, job=job, positive=positive, timing=schedule)
        if audio_mode == "forced":
            pcm = timing.align_audio(pcm, schedule["output"])
        return video, pcm, context, {"samples": av["audio_scaled"] / av["audio_scale"], "type": "audio"}, positive


class Upscale:
    CATEGORY, FUNCTION, RETURN_TYPES = CATEGORY, "run", ("LATENT", "STRING")
    RETURN_NAMES = ("latent", "尺寸与模型")

    @classmethod
    def INPUT_TYPES(cls):
        files = folder_paths.get_filename_list("latent_upscale_models")

        def choices(kind):
            return ([upscale.AUTO, *upscale.candidates(files, kind)], {
                "default": upscale.AUTO, "advanced": True, "tooltip": f"仅切到 {kind} 时生效"})

        return {"required": {
            "latent": ("LATENT",),
            "use_3d": ("BOOLEAN", {"default": True, "label_on": "3D", "label_off": "2D",
                                   "tooltip": "开为 3D，关为 2D。自动调用对应原版节点与权重，保留时间轴。"}),
            "scale": ("FLOAT", {"default": 1.5, "min": 1., "max": 4., "step": .05,
                                "tooltip": "空间放大倍率，输出宽高自动对齐 32 像素"}),
            "model_2d": choices("2D"), "model_3d": choices("3D"),
            "chunking": ("BOOLEAN", {"default": True, "advanced": True}),
            "sharpness_2d": ("INT", {"default": 1, "min": 1, "max": 6, "advanced": True}),
            "chunk_frames_2d": ("INT", {"default": 32, "min": 4, "max": 256, "step": 4, "advanced": True}),
            "force_unload": ("BOOLEAN", {"default": True, "advanced": True}),
            "device": (["cuda", "rocm", "cpu"], {"advanced": True}),
            "precision": (["bf16", "fp16", "fp32"], {"advanced": True})}}

    def run(self, **kwargs):
        # Resolve at execution time because ComfyUI loads extensions in arbitrary order.
        from nodes import NODE_CLASS_MAPPINGS as registry
        files = folder_paths.get_filename_list("latent_upscale_models")
        return upscale.dispatch(registry, files, **kwargs)


class Refine:
    CATEGORY, FUNCTION, RETURN_TYPES = CATEGORY, "run", ("LATENT",)

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"samples": ("LATENT",), "context": ("TELA_H3_CONTEXT",), "seed": SEED,
                             "steps": ("INT", {"default": 3, "min": 1, "max": 200}),
                             "cfg": CFG, "sampler": (["euler", "lcm"],),
                             "denoise": ("FLOAT", {"default": .25, "min": .001, "max": 1., "step": .01})},
                "optional": {"sigmas": ("SIGMAS",), "lora_config": MODEL, "positive": ("CONDITIONING",)}}

    def run(self, samples, context, seed, steps, cfg, sampler, denoise, sigmas=None, lora_config=None, positive=None):
        server, first = context["server"], context["job"]
        if protocol.status(server["url"])["engine_id"] != first["engine_id"]:
            raise RuntimeError("The server restarted. Re-run Generate.")
        x = samples["samples"]
        base = context["config"]
        controls.check_cfg(base, base["frames"], cfg)
        if positive is not None and (cfg > 1 or context["positive"] is None):
            raise ValueError("External H3 conditioning requires a text or picture context and CFG <= 1")
        if positive is None and cfg <= 1:
            positive = context["positive"]
        s = protocol.sigmas(steps, denoise) if sigmas is None else protocol.schedule(sigmas)
        config = dict(context["config"], seed=seed, steps=len(s)-1, cfg=cfg, sampler=sampler,
                      width=x.shape[-1]*16, height=x.shape[-2]*16, sigmas=s.tolist())
        if lora_config is not None:
            if (lora_config["url"], lora_config["model"]) != (server["url"], server["model"]):
                raise ValueError("Refine LoRAs must target the same server and checkpoint")
            config["loras"] = lora_config["loras"]
        if "stages" in context:
            return (continuation.refine(server, context, x, config, call, scene_refs,
                                        mm.throw_exception_if_processing_interrupted),)
        data = protocol.refine_payload(x, context["av"], base["frames"], positive, base["width"] * base["height"])
        result, job = call(server, config, context["refs"], latent=data, engine=first["engine_id"])
        if first["weight_loads"] != job["weight_loads"]:
            logging.warning("Tela reloaded DiT weights between Generate and Refine")
        return (result,)


class Free:
    CATEGORY, FUNCTION, RETURN_TYPES, OUTPUT_NODE = CATEGORY, "run", ("STRING",), True

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"server": MODEL}, "optional": {"after": ("LATENT",)}}

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def run(self, server, after=None):
        url = server["url"]
        info = protocol.status(url)
        if info["jobs_in_progress"] or info["jobs_queued"]:
            raise RuntimeError("Tela is busy. VRAM release skipped.")
        return (protocol.checked(requests.post(url + "/h3/free", timeout=(5, 180))).text,)


NODE_CLASS_MAPPINGS = {
    "TelaBridgeConfigure": Configure,
    "TelaBridgeLoRAStack": LoRAStack,
    "TelaBridgeTimeline": Timeline,
    "TelaBridgeStoryGenerate": StoryGenerate,
    "TelaBridgeUpscale": Upscale,
    "TelaBridgeRefine": Refine,
    "TelaBridgeCheck": Check,
    "TelaBridgeFree": Free,
    "TelaBridgePromptOutput": PromptOutput,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "TelaBridgeConfigure": "Tela Load / Configure",
    "TelaBridgeLoRAStack": "Tela H3 LoRA 堆叠",
    "TelaBridgeTimeline": "Tela H3 分段时间轴",
    "TelaBridgeStoryGenerate": "Tela FL2VA / Ref2VA · 分段生成",
    "TelaBridgeUpscale": "Tela H3 Latent 放大 · 2D / 3D",
    "TelaBridgeRefine": "Tela Refine",
    "TelaBridgeCheck": "Tela Check Runtime",
    "TelaBridgeFree": "Tela Release VRAM",
    "TelaBridgePromptOutput": "Tela 本地提示词预览与模型卸载",
}
