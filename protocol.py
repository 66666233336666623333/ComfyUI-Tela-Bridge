"""Tela H3 wire format. Audio stays in Tela sampling space until native PCM decode."""
import json
import math
import struct
import time
from urllib.parse import urlsplit

import requests
import torch
from safetensors.torch import load, save

if __package__:
    from . import storyboard
else:
    import storyboard


def schedule(values):
    x = values.detach().to("cpu", torch.float32).contiguous()
    if (x.ndim != 1 or not 2 <= x.numel() <= 201 or not x.isfinite().all()
            or x[0] > 1 or x[-1] != 0 or not (x[:-1] > x[1:]).all()):
        raise ValueError("H3 sigmas must decrease strictly from at most 1 to 0")
    return x


def sigmas(steps, denoise):
    if not 1 <= steps <= 200 or not 0 < denoise <= 1:
        raise ValueError("Use 1–200 steps and 0 < denoise <= 1")
    length = int(steps / denoise)
    offsets = torch.arange(length - steps, length, dtype=torch.float64) * (1000 / length)
    if length <= 1000:
        offsets.floor_()
    t = (1 - offsets / 1000).float()
    return schedule(torch.cat((12 * t / (1 + 11 * t), torch.zeros(1))))


def video_tensor(x, frames):
    if frames < 5 or frames % 17 != 5:
        raise ValueError("H3 expects 17n+5 frames, e.g. 22, 39, 56, 73")
    if (x.ndim != 5 or x.shape[:3] != (1, 24, frames // 17 * 5 + 2)
            or any(d <= 0 or d % 2 for d in x.shape[-2:]) or not x.is_floating_point()):
        raise ValueError(f"Expected H3 [1,24,T,H/16,W/16] with unchanged time and even grid, got {tuple(x.shape)}")
    x = x.detach().to("cpu", torch.float32).contiguous()
    if not x.isfinite().all():
        raise ValueError("Video contains NaN or infinity")
    return x


def check_audio(av, frames):
    a, scale = av["audio_scaled"], av["audio_scale"]
    if (a.shape != (1, 32, 2, round(frames * 5 / 3)) or scale.shape != (1,)
            or a.dtype != torch.float32 or scale.dtype != torch.float32
            or not a.isfinite().all() or not scale.isfinite().all() or scale.item() <= 0):
        raise ValueError("Invalid H3 audio layout, time or scale")


def to_conditioning(data):
    if "text" not in data:
        return None
    refs = []
    while (key := f"ref_{len(refs)}") in data:
        x = data[key]
        refs.append(dict(kind="image", latent_h=x.shape[-2], latent_w=x.shape[-1], latent=x))
    visual, audio = data["augmentation"].tolist()
    return [[data["text"], dict(minimax_refs=refs, minimax_token_tags=data["tags"],
                                minimax_visual_cond_noise_aug=visual, minimax_audio_cond_noise_aug=audio)]]


def condition_tensors(positive):
    if len(positive) != 1:
        raise ValueError("Expected one H3 positive conditioning entry")
    text, meta = positive[0]
    if (text.ndim != 3 or text.shape[0] != 1 or text.shape[2] != 5120 or not 1 <= text.shape[1] <= 32768
            or not text.is_floating_point() or not text.isfinite().all() or meta.get("minimax_keyframes")):
        raise ValueError("Expected finite H3 [1,N,5120] text with optional picture references")
    tags = meta.get("minimax_token_tags")
    tags = torch.ones(text.shape[1], dtype=torch.uint8) if tags is None else tags.detach().cpu().flatten()
    if tags.numel() != text.shape[1] or not ((tags == 0) | (tags == 1)).all():
        raise ValueError("Invalid H3 token tags")
    aug = torch.tensor([meta.get("minimax_visual_cond_noise_aug", .999),
                        meta.get("minimax_audio_cond_noise_aug", 1.)], dtype=torch.float32)
    if not ((aug >= 0) & (aug <= 1)).all():
        raise ValueError("H3 noise augmentation must be in [0,1]")
    tensors = dict(text=text.detach().to("cpu", torch.bfloat16).contiguous(), tags=tags.byte(), augmentation=aug)
    for i, ref in enumerate(meta.get("minimax_refs") or []):
        if ref["kind"] != "image":
            raise ValueError("For video or sound references use the original Tela context")
        x = ref["latent"].detach().to("cpu", torch.float32).contiguous()
        if x.shape != (1, 24, 1, ref["latent_h"], ref["latent_w"]) or not x.isfinite().all():
            raise ValueError("Invalid H3 picture latent")
        tensors[f"ref_{i}"] = x
    return tensors


def refine_payload(x, av, frames, positive=None, source_pixels=None):
    check_audio(av, frames)
    tensors = dict(video=video_tensor(x, frames), **av)
    if positive is not None:
        tensors.update(condition_tensors(positive))
        tensors["source_pixels"] = torch.tensor([source_pixels or x.shape[-1] * x.shape[-2] * 256], dtype=torch.float32)
    return save(tensors)


def unpack(raw, config, generated, *, native_pcm=False):
    length, = struct.unpack_from("<Q", raw)
    if length > min(len(raw) - 8, 1024 * 1024):
        raise ValueError("Invalid Safetensors header")
    meta = json.loads(raw[8:8 + length]).get("__metadata__", {})
    frames = config["frames"]
    if (meta.get("format"), meta.get("fps"), meta.get("frames")) != ("tela-h3-v1", "24", str(frames)):
        raise ValueError(f"Unexpected Tela media metadata {meta}")
    data = load(raw)
    x = data["video"]
    if x.dtype != torch.float32 or tuple(d * 16 for d in x.shape[-2:]) != (config["height"], config["width"]):
        raise ValueError("The server changed spatial geometry or dtype")
    output = {"samples": video_tensor(x, frames)}
    if not generated:
        return output
    av = {k: data[k] for k in ("audio_scaled", "audio_scale")}
    check_audio(av, frames)
    pcm, rate = data["pcm"], int(meta["audio_rate"])
    if (pcm.ndim != 2 or pcm.shape[1] != 2 or not pcm.shape[0] or pcm.dtype != torch.float32
            or rate < 1 or not pcm.isfinite().all()):
        raise ValueError("Invalid stereo PCM")
    if not native_pcm:
        pcm = align_pcm(pcm, rate, frames, config.get("audio"))
    return output, {"waveform": pcm.t().unsqueeze(0).contiguous(), "sample_rate": rate}, av, to_conditioning(data)


def align_pcm(pcm, rate, frames, mode):
    # Generated audio has a 40 Hz latent clock. Preserve a forced source verbatim.
    if mode != "generate":
        return pcm
    target = round(frames * rate / 24)
    delta = target - len(pcm)
    if abs(delta) > math.ceil(rate / 80):
        raise ValueError("Generated PCM duration differs by more than half an audio token")
    if delta > 0:
        return torch.nn.functional.pad(pcm, (0, 0, 0, delta))
    return pcm[:target]


def check_options(job, config):
    if config.get("model", "default") != "default" and job.get("model") != config["model"]:
        raise RuntimeError(f"Tela 返回的模型与选择不符：{job.get('model')} / {config['model']}")
    expected, used = config.get("loras", []), job.get("loras")
    if used is not None or len(expected) > 1:
        if used is None or len(used) != len(expected) or any(
            a["name"] != b["name"] or not math.isclose(a["weight"], b["weight"], rel_tol=1e-6)
            for a, b in zip(expected, used)
        ):
            raise RuntimeError("Tela did not confirm the requested LoRA names, order and weights")
    if "window_frames" not in config:
        return
    windows, frames = job.get("windows"), config["frames"]
    if not windows or (0 < config["window_frames"] < frames and len(windows) == 1):
        raise RuntimeError("Tela did not confirm the requested window plan. Update the bridge server.")
    if "window_plan" in config:
        storyboard.verify(config["window_plan"], windows)
    for kind, total in (("video", frames // 17 * 5 + 2), ("audio", round(frames * 5 / 3))):
        end = 0
        for w in windows:
            begin, length = w[kind + "_begin"], w[kind + "_len"]
            if begin < 0 or begin > end or begin + length <= end:
                raise RuntimeError(f"Invalid {kind} window sequence")
            end = begin + length
        if end != total:
            raise RuntimeError(f"Missing {kind} window tail")


def checked(response):
    if not response.ok:
        raise RuntimeError(f"Tela HTTP {response.status_code} {response.text[:1500]}")
    return response


def status(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.query or parsed.fragment:
        raise ValueError("Use a Tela HTTP(S) base URL")
    info = checked(requests.get(url.rstrip("/") + "/h3/status", timeout=(5, 10))).json()
    if info.get("latent_protocol") != 1 or info.get("abi_version") != 4 or not info.get("ready"):
        raise RuntimeError("Expected a ready Tela Bridge v1 server on ABI 4")
    return info


def models(url):
    response = checked(requests.get(url.rstrip("/") + "/v1/models", timeout=(5, 20)))
    return response.json()["data"]


def submit(url, config, refs, timeout, progress, interrupt, latent=None, engine=None, prefix=None, packed=None,
           native_pcm=False):
    url = url.rstrip("/")
    mode = "refine" if latent is not None else "generate"
    files = [("config", (None, json.dumps(config, allow_nan=False, ensure_ascii=False), "application/json")), *refs]
    if packed is not None:
        if prefix is not None or refs or latent is not None:
            raise ValueError("Packed H3 requests must own all conditioning")
        mode = "request"
        files.append(("request", ("request.safetensors", packed, "application/octet-stream")))
    if prefix is not None:
        files.append(("prefix", ("prefix.safetensors", prefix, "application/octet-stream")))
    if latent is not None:
        files.append(("latent", ("av.safetensors", latent, "application/octet-stream")))
    if sum(len(part[1]) for _, part in files) > (512 << 20) - 65536:
        raise ValueError("Tela request exceeds 512 MiB. Reduce reference size, resolution or duration.")
    interrupt()
    start = time.monotonic()
    with requests.Session() as client:
        job = checked(client.post(url + "/h3/" + mode, files=files, timeout=(10, min(180, timeout)))).json()
        endpoint = url + "/v1/videos/" + job["id"]
        try:
            while True:
                interrupt()
                if time.monotonic() - start > timeout:
                    raise TimeoutError(f"Tela timeout after {timeout}s, job {job['id']}")
                if job.get("object") != "h3.latent" or (engine and job.get("engine_id") != engine):
                    raise RuntimeError("Tela Engine changed. Run Generate again.")
                progress(job["progress"])
                if job["status"] == "completed":
                    break
                if job["status"] == "failed":
                    raise RuntimeError(f"Tela {mode} {job['id']} {job['error']['message']}")
                time.sleep(.35)
                job = checked(client.get(endpoint, timeout=(5, 15))).json()
            if latent is not None and job.get("sigmas") != torch.tensor(config["sigmas"], dtype=torch.float32).tolist():
                raise RuntimeError("Tela did not apply the requested H3 schedule")
            check_options(job, config)
            raw = checked(client.get(endpoint + "/content", timeout=(10, 180))).content
            interrupt()
            result = unpack(raw, dict(config, audio="generate") if packed is not None else config,
                            latent is None, native_pcm=native_pcm)
            print("[Tela Bridge]", mode, json.dumps(job, ensure_ascii=False), flush=True)
            return result, job
        finally:
            try:
                client.delete(endpoint, timeout=(5, 10))
            except requests.RequestException:
                pass
