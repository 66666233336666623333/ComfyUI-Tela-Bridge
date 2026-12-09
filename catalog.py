"""Read the same single-file H3 layouts as Tela v0.5.1, without loading DiT weights."""
from functools import lru_cache
import json
from pathlib import Path
import struct

PROBE = "blocks.0.attn.qkv_proj."
CONVROT = b'{"format": "int8_tensorwise", "convrot": true, "convrot_groupsize": 256}'


def inspect_model(path):
    try:
        stat = path.stat()
        return _inspect(path, stat.st_size, stat.st_mtime_ns)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, struct.error):
        return None, "无法读取有效的 Safetensors 文件头"


@lru_cache(maxsize=256)
def _inspect(path, size, modified):
    with path.open("rb") as f:
        length, = struct.unpack("<Q", f.read(8))
        if length > min(100_000_000, size - 8):
            raise ValueError("invalid header size")
        header = json.loads(f.read(length))
        for prefix in ("model.diffusion_model.", ""):
            if prefix + "adaln_t_table" in header:
                break
        else:
            return None, "缺少 H3 裁剪版 adaln_t_table"
        # Sfumato INT4 stores its AdaLN table and quantized blocks under different roots.
        for root in ("model.diffusion_model.", ""):
            q = root + PROBE
            if q + "q_weight" in header and q + "w_scale" in header:
                return "W4A8", ""
            if q + "weight" in header:
                break
        weight = header.get(q + "weight", {})
        quant = header.get(q + "comfy_quant")
        dtype, shape = weight.get("dtype"), weight.get("shape")
        if dtype == "U8" and q + "weight_scale_2" in header:
            if quant is not None:
                return None, "ComfyUI NVFP4 的分块缩放布局不兼容 Tela 0.5.1"
            if shape == [21504, 2688]:
                return "NVFP4", ""
        if dtype == "I8" and shape == [21504, 5376] and quant:
            start, end = quant["data_offsets"]
            if 0 <= start < end <= size - length - 8 and end - start == len(CONVROT):
                f.seek(8 + length + start)
                if f.read(end - start) == CONVROT:
                    return "INT8", ""
        if dtype in ("BF16", "F16", "F32") and shape == [21504, 5376]:
            return dtype, ""
        return None, "量化或投影布局未获当前 H3 加载器支持"


def local_models(comfy_models):
    runtime = Path(__file__).resolve().parents[1] / "Tela-runtime" / "models"
    result = {}
    for root in (runtime, Path(comfy_models)):
        for p in (root / "diffusion_models").glob("*.safetensors"):
            if p.name not in result and not p.name.startswith("."):
                result[p.name] = inspect_model(p)
    return result


def check_family(name, keyframes):
    low = name.lower()
    if keyframes and "ref2va" in low:
        raise ValueError("首尾帧节点需要 FL2VA，请切换模型和对应 LoRA")
    if not keyframes and "fl2va" in low:
        raise ValueError("当前节点需要 Ref2VA。若要使用首尾帧模型，请打开 Tela-FL2VA 工作流")


def check_story(model, keyframes, loras):
    fl = "fl2va" in model.lower()
    if fl and not keyframes:
        raise ValueError("FL2VA 禁止多参，请将时间轴切换到首尾帧模式")
    for lora in loras:
        if ("ref2v" if fl else "fl2v") in lora["name"].lower():
            raise ValueError(f"模型与 LoRA 类型不匹配，请关闭或更换 {lora['name']}")


def check_selected(info, name, entries):
    name = info["default_model"] if name == "default" else name
    if not any(m.get("id") == name and m.get("family") == "h3" and
               m.get("capabilities", {}).get("video") for m in entries):
        raise ValueError(f"Tela 未列出此 H3 视频模型，请检查服务端目录并刷新模型列表：{name}")
    return name
