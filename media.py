"""Only reference media is encoded. Generated video never passes through this module."""
import io
import wave
from fractions import Fraction

import av
import numpy as np
from PIL import Image


def rgb(frame):
    return (frame.detach().cpu().numpy()[..., :3].clip(0, 1) * 255).round().astype(np.uint8)


def pictures(images, role="ref"):
    if role != "ref" and len(images) != 1:
        raise ValueError("Each first/last frame input must contain exactly one image")
    for frame in images:
        out = io.BytesIO()
        Image.fromarray(rgb(frame)).save(out, "PNG")
        yield role, ("picture.png", out.getvalue(), "image/png")


def _waveform(audio):
    x = audio["waveform"].detach().cpu()
    if x.ndim != 3 or x.shape[0] != 1 or x.shape[1] not in (1, 2):
        raise ValueError("Expected mono or stereo AUDIO with batch 1")
    if audio["sample_rate"] <= 0 or x.shape[2] < audio["sample_rate"] / 40 or not x.isfinite().all():
        raise ValueError("参考音频至少需要 25 毫秒的有效采样")
    return (x[0].t().float().numpy().clip(-1, 1) * 32767).round().astype("<i2")


def sound(audio):
    x = _waveform(audio)
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(x.shape[1])
        f.setsampwidth(2)
        f.setframerate(audio["sample_rate"])
        f.writeframes(x.tobytes())
    return "ref", ("reference.wav", out.getvalue(), "audio/wav")


def movie(video, use_video_audio=False):
    parts = video.get_components()
    audio = getattr(parts, "audio", None) if use_video_audio else None
    if parts.frame_rate <= 0 or len(parts.images) * 24 / parts.frame_rate < 5:
        raise ValueError("参考视频换算到 24 fps 后至少需要 5 帧")
    out = io.BytesIO()
    with av.open(out, mode="w", format="matroska") as container:
        stream = container.add_stream("ffv1", rate=Fraction(parts.frame_rate).limit_denominator(100000))
        stream.width, stream.height = parts.images.shape[2], parts.images.shape[1]
        stream.pix_fmt = "bgr0"
        if audio is not None:
            pcm = _waveform(audio)
            rate = int(audio["sample_rate"])
            track = container.add_stream("pcm_s16le", rate=rate)
            track.layout = "stereo" if pcm.shape[1] == 2 else "mono"
            for start in range(0, len(pcm), 2048):
                chunk = pcm[start:start+2048].reshape(1, -1)
                samples = av.AudioFrame.from_ndarray(chunk, format="s16", layout=track.layout.name)
                samples.sample_rate, samples.pts, samples.time_base = rate, start, Fraction(1, rate)
                for packet in track.encode(samples):
                    container.mux(packet)
            for packet in track.encode():
                container.mux(packet)
        for frame in parts.images:
            for packet in stream.encode(av.VideoFrame.from_ndarray(rgb(frame), format="rgb24")):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    name = "reference-audio.mkv" if audio is not None else "reference.mkv"
    return "ref", (name, out.getvalue(), "video/x-matroska")


def validate(refs, audio_mode="generate", window_frames=0):
    videos = [f for _, f in refs if f[2].startswith("video/")]
    audio = sum(f[2].startswith("audio/") for _, f in refs)
    embedded = len(videos) == 1 and videos[0][0] == "reference-audio.mkv"
    if audio > 1:
        raise ValueError("Tela 只支持一路独立音频，请仅勾选一个音频槽")
    if embedded and audio:
        raise ValueError("独立音频将覆盖单视频原声，请关闭「保留视频音频」或取消独立音频")
    if audio_mode == "forced" and not (audio or embedded):
        raise ValueError("forced 需要一路独立音频或唯一视频的原声。多视频必须指定独立音频")
    if len(videos) > 16 or (len(videos) > 1 and window_frames):
        raise ValueError("Tela 最多支持 16 路视频，多视频时请关闭手动分窗")
    if sum(len(f[1]) for _, f in refs) > (512 << 20) - 65536:
        raise ValueError("参考素材已超过 Tela 512 MiB 请求限制，请缩短视频或降低参考分辨率")


def selected(use_video_audio=True, **slots):
    def active(kind, n):
        names = (f"{kind}_{i}" for i in range(1, n+1))
        return [(k, slots[k]) for k in names if slots.get(k) is not None]

    images, audio, videos = active("image", 9), active("audio", 3), active("video", 3)
    count = sum(len(batch) for _, batch in images)
    if not count + len(audio) + len(videos):
        raise ValueError("请在参考选通器里至少勾选一个文件")
    if count > 9 or count + len(audio) + len(videos) > 12 or len(audio) > 1:
        raise ValueError("选通器最多 9 张图片、3 路视频、1 路独立音频，合计不超过 12 项")
    refs, lines = [], []
    for name, batch in images:
        for ref in pictures(batch):
            refs.append(ref)
            lines.append(f"{name} → <Picture {len(refs)}>")
    tracks = 0
    for i, (name, video) in enumerate(videos, 1):
        ref = movie(video, use_video_audio)
        refs.append(ref)
        if ref[1][0] == "reference-audio.mkv":
            tracks += 1
            lines.append(f"{name}.audio → <Audio {tracks}>")
        lines.append(f"{name} → <Video {i}>")
    for name, waveform in audio:
        refs.append(sound(waveform))
        lines.append(f"{name} → <Audio {tracks + 1}>")
    validate(refs)
    if len(videos) > 1:
        lines.append("多视频不支持手动分窗，forced 需另选一路独立音频")
    lines.append(f"上传 {sum(len(f[1]) for _, f in refs) / 2**20:.2f} MiB。视频由 Tela 对齐到 24 fps、17n+5 帧")
    return tuple(refs), "\n".join(lines)


def timeline_refs(item, root):
    from .segments import resolve, track_info
    import mimetypes
    result, pixels, size = [], 0, 0
    for name, kind in item["files"]:
        path = resolve(root, name, kind)
        suffix = path.suffix.lower()
        mime = mimetypes.guess_type(name)[0] or f"{kind}/{suffix[1:]}"
        if kind == "image":
            with Image.open(path) as pic:
                if getattr(pic, "n_frames", 1) > 1:
                    raise ValueError("请使用静态参考图片")
                pixels += pic.width * pic.height
                if pixels * 3 > (512 << 20):
                    raise ValueError("参考图解码后合计超过 512 MiB，请降低分辨率")
                pic.verify()
            raw = path.read_bytes()
        else:
            with av.open(str(path)) as src:
                stream = track_info(src, kind, name, item["timing"])
                if kind == "video":
                    out = io.BytesIO()
                    with av.open(out, mode="w", format="matroska") as dst:
                        track = dst.add_stream_from_template(stream)
                        for packet in src.demux(stream):
                            if packet.dts is not None:
                                packet.stream = track
                                dst.mux(packet)
                    raw, suffix, mime = out.getvalue(), ".mkv", "video/x-matroska"
                else:
                    raw = path.read_bytes()
        size += len(raw)
        if size > (512 << 20) - 65536:
            raise ValueError("素材合计过大，超过 512 MiB 上传限制")
        role = item["roles"][len(result)] if "roles" in item else "ref"
        result.append((role, ("reference"+suffix, raw, mime)))
    return tuple(result)
