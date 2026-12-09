"""H3 canvas labels shared by the node, saved graphs and verification tools."""
from math import gcd, sqrt

RATIOS = ((21, 9), (16, 9), (4, 3), (1, 1), (3, 4), (9, 16))


def aspect(w, h):
    divisor = gcd(w, h)
    return f"{w // divisor}:{h // divisor}"


def _canvases():
    # Match ComfyUI adapt_canvas and Tela geometry.cpp. Round each axis independently.
    sizes = {}
    for mp in (None, 0.92, 0.57, 0.38):
        for a, b in RATIOS:
            if mp is None:
                scale = min(768 / min(a, b), sqrt(768 * 1344 / (a * b)))
                group = "H3 768"
            else:
                scale = sqrt(mp * 1024 * 1024 / (a * b))
                group = f"Tela {mp} MP"
            w, h = (32 * round(axis * scale / 32) for axis in (a, b))
            target = f"{a}:{b}"
            actual = aspect(w, h)
            ratio = target if target == actual else f"≈{target}（{actual}）"
            sizes.setdefault((w, h), f"{group} · {w}×{h} · {ratio}")
    # Keep the existing Scene 3 canvas and its landscape counterpart.
    for w, h in ((736, 1024), (1024, 736)):
        sizes[w, h] = f"Tela · {w}×{h} · {aspect(w, h)}"
    return {label: wh for wh, label in sizes.items()}


SIZES = _canvases()


def label_for(width, height):
    return next(label for label, wh in SIZES.items() if wh == (width, height))


def resolve(label):
    if label not in SIZES:
        raise ValueError("请选择列表中的 H3 分辨率档位")
    return SIZES[label]
