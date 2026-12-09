"""Validation shared by the Comfy nodes and CPU tests."""
import math


def stack(server, slots):
    loras = list(server["loras"])
    for enabled, name, weight in slots:
        if not enabled:
            continue
        name = name.strip()
        if name in ("", ".", "..", "None") or any(c in name for c in "/\\:\0"):
            raise ValueError("请选择 Tela 模型目录中的 LoRA 文件名，不能使用路径")
        if type(weight) not in (int, float) or not math.isfinite(weight) or abs(weight) > 10:
            raise ValueError("LoRA 权重必须在 -10 到 10 之间")
        loras.append(dict(name=name, weight=weight))
    if len(loras) > 16:
        raise ValueError("Tela 最多允许 16 个 LoRA，请关闭多余槽位")
    return dict(server, loras=loras)


def windows(window_frames, window_overlap, window_blend, window_rope):
    if window_frames and not (39 <= window_frames <= 2878 and window_frames % 17 == 5):
        raise ValueError("手动窗口长度需为 17n+5 帧，最少 39 帧。自动分窗请用 0")
    if not 0 <= window_overlap < (window_frames or 2878):
        raise ValueError("重叠帧数必须小于窗口长度")
    if window_blend not in ("average", "pin", "auto", "warmup") or window_rope not in ("local", "global"):
        raise ValueError("未知的 Tela 分窗策略")
    return dict(window_frames=window_frames, window_overlap=window_overlap,
                window_blend=window_blend, window_rope=window_rope)


def check_cfg(plan, frames, cfg):
    if 0 < plan.get("window_frames", 0) < frames and cfg > 1:
        raise ValueError("Tela 分窗采样要求 Generate 和 Refine 的 CFG 均不超过 1")
