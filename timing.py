"""Map user time to a single H3 timeline. Crop only decoded frames and presentation PCM."""
import math
from decimal import Decimal, ROUND_HALF_UP


FPS = 24
MAX_FRAMES = 2878


def _frames(seconds):
    return int((seconds * FPS).to_integral_value(rounding=ROUND_HALF_UP))


def _cover(n):
    return 5 + 17 * max(0, (n - 5 + 16) // 17)


def plan(segment_seconds, segments, overlap_seconds, window_blend="average", window_rope="local"):
    if type(segments) is not int or not 1 <= segments <= 168:
        raise ValueError("段数须在 1 到 168 之间")
    if not all(math.isfinite(x) for x in (segment_seconds, overlap_seconds)):
        raise ValueError("时长必须是有限数值")
    length, overlap = map(lambda x: Decimal(str(x)), (segment_seconds, overlap_seconds))
    if length <= 0 or overlap < 0 or (segments > 1 and overlap >= length):
        raise ValueError("单段时长应为正，相邻段的重叠须小于单段时长")
    # Round once, so fractional frames do not accumulate across a long sequence.
    target = _frames(length * segments - overlap * (segments - 1))
    if not 1 <= target <= MAX_FRAMES:
        raise ValueError("合并后时长超出 Tela 范围，24 fps 最多 2878 帧（约 119.92 秒）")
    frames = _cover(target)
    window = shared = 0
    count = None
    if segments > 1:
        window = max(39, _cover(_frames(length)))
        # The sampler slides by multiples of 5 latent positions (17 displayed frames).
        # Minimum native overlap is 7 latent positions. Zero logical overlap must
        # not turn into Tela's special auto-overlap option.
        hop = min(window - 22, max(17, 17 * ((_frames(length - overlap) + 8) // 17)))
        shared = window - hop
        count = 1 + max(0, (frames - window + hop - 1) // hop)
    windows = dict(window_frames=window, window_overlap=shared,
                   window_blend=window_blend, window_rope=window_rope)
    line = (f"单段 {length} 秒 × {segments} 段，重叠 {overlap if segments > 1 else 0} 秒\n"
            f"成片 {target / FPS:.3f} 秒 · {target} 帧 · 24 fps\n"
            f"H3 采样 {frames} 帧，最终裁去 {frames - target} 帧\n")
    line += (f"Tela {count} 窗，每窗 {window} 帧，重叠 {shared} 帧"
             if count else "单段模式，Tela 按显存自动分窗")
    return dict(frames=frames, output=target, windows=windows, window_count=count, report=line)


def align_audio(audio, target):
    import torch
    wave, rate = audio["waveform"], audio["sample_rate"]
    if wave.ndim != 3 or rate < 1 or not wave.shape[-1]:
        raise ValueError("无效的 ComfyUI AUDIO")
    n = round(target * rate / FPS)
    wave = wave[..., :n]
    if wave.shape[-1] < n:
        wave = torch.nn.functional.pad(wave, (0, n - wave.shape[-1]))
    return dict(audio, waveform=wave)


def finish(images, audio, timing):
    target = timing["output"]
    if len(images) != timing["frames"] or not 0 < target <= len(images):
        raise ValueError("解码帧数与时长规划不一致，请检查是否保留了完整 H3 时间轴")
    return (images if target == len(images) else images[:target]), align_audio(audio, target)
