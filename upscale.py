"""Delegate to the installed LBH V3 nodes. No model loading or tensor math here."""
import re
from pathlib import Path

if __package__:
    from .presets import aspect
else:
    from presets import aspect

AUTO = "自动"
ORIGINAL = {"2D": "MinimaxH3LatentUpscalerNode2D", "3D": "MinimaxH3LatentUpscaler3D"}


def candidates(files, kind):
    # Avoid accidentally loading another architecture's weights, including other latent upscalers.
    pattern = re.compile(rf"(?:^|[_. -]){kind}(?:[_. -]|$)", re.I)
    return sorted(name for name in files if name.lower().endswith((".safetensors", ".pth"))
                  and pattern.search(Path(name).stem))


def _model(files, kind, selected):
    choices = candidates(files, kind)
    if selected == AUTO:
        default = f"minimax_h3_latent_upscaler_{kind.lower()}_conv_v1_bf16.safetensors"
        matches = [name for name in choices if Path(name).name.lower() == default]
        if len(matches) == 1:
            return matches[0]
        if len(choices) == 1 and "h3" in choices[0].lower():
            return choices[0]
    elif selected in choices:
        return selected
    raise ValueError(f"请检查 models/latent_upscale_models 中的 H3 {kind} 权重，并在高级选项中选择对应模型")


def dispatch(registry, files, latent, use_3d, scale, model_2d=AUTO, model_3d=AUTO,
             chunking=True, sharpness_2d=1, chunk_frames_2d=32, force_unload=True,
             device="cuda", precision="bf16"):
    kind = "3D" if use_3d else "2D"
    node = registry.get(ORIGINAL[kind])
    if not callable(getattr(node, "execute", None)):
        raise RuntimeError(f"找不到原版 H3 {kind} 节点 {ORIGINAL[kind]}，请检查 LBH H3 Latent Upscaler 安装")
    src = latent["samples"]
    if len(src.shape) != 5 or src.shape[1] != 24:
        raise ValueError("需要 H3 视频 Latent [B, 24, T, H, W]")
    model = _model(files, kind, model_3d if use_3d else model_2d)
    if use_3d:
        options = dict(enable_temporal_chunking=chunking)
    else:
        chunks = (dict(temporal_chunking="chunked", chunk_frames=chunk_frames_2d)
                  if chunking else dict(temporal_chunking="single pass"))
        options = dict(sharpness=sharpness_2d, temporal_chunking=chunks)
    out = node.execute(latent=latent, model_name=model, mode={"mode": "scale by multiplier", "scale": scale},
                       align=32, force_unload=force_unload, device=device, precision=precision, **options)[0]
    dst = out["samples"]
    expected = tuple(2 * round(n * scale / 2) for n in src.shape[-2:])
    if dst.shape[:3] != src.shape[:3] or dst.shape[3:] != expected or dst.dtype != src.dtype:
        raise ValueError(f"H3 {kind} 输出异常，输入 {src.shape} {src.dtype}，输出 {dst.shape} {dst.dtype}")
    h, w = (v * 16 for v in dst.shape[-2:])
    return out, (f"{kind} · {scale:g}× · {src.shape[-1]*16}×{src.shape[-2]*16} → {w}×{h}（{aspect(w, h)}）"
                 f"\n{model}")
