"""One physical H3 request per logical scene. No decoding/re-encoding of generated video."""
from collections import OrderedDict
import hashlib
import io
import av
import json
import logging
from threading import Lock

import torch
from safetensors.torch import load, save
if __package__:
    from . import protocol
else:
    import protocol


def tick(frame, rate):
    return (frame * rate + 12) // 24


def span(history, frames, overlap):
    if not 0 < overlap < min(history, frames) or any(f % 17 != 5 for f in (history, frames, overlap)):
        raise ValueError("无效的音视频接续长度")
    return overlap // 17 * 5 + 2, tick(history,40) + tick(frames,40) - tick(history+frames-overlap,40)


def prefix(video, av, v, a):
    if video.shape[2] < v or av["audio_scaled"].shape[-1] < a:
        raise ValueError("上段上下文短于接续区")
    return save(dict(video=video[:,:,-v:].contiguous(),
                     audio_scaled=av["audio_scaled"][...,-a:].contiguous(), audio_scale=av["audio_scale"]))


def verify(video, av, payload, v, a, tail=False):
    expected = load(payload)
    actual = video[:,:,-v:] if tail else video[:,:,:v]
    if not torch.equal(actual,expected["video"]):
        raise RuntimeError("Tela 未逐值锁定接续区视频，已中止拼接")
    if av is not None:
        sound = av["audio_scaled"]
        actual = sound[...,-a:] if tail else sound[...,:a]
        if not torch.equal(actual,expected["audio_scaled"]) or not torch.equal(av["audio_scale"],expected["audio_scale"]):
            raise RuntimeError("Tela 未逐值锁定接续区音频，已中止拼接")
    logging.info("Tela D2-C verified exact prefix video=%d audio=%d", v, a if av is not None else 0)


def digest(refs):
    h=hashlib.sha256()
    for role,(name,data,mime) in refs:
        h.update(json.dumps([role,name,mime]).encode())
        if not mime.startswith("video/"):
            h.update(hashlib.sha256(data).digest())
            continue
        # Stripping the soundtrack creates a fresh Matroska segment UID each time.
        # Hash the compressed stream and its timing, without decoding any frames.
        with av.open(io.BytesIO(data)) as container:
            stream=container.streams.video[0]
            h.update(json.dumps([stream.codec_context.name,stream.width,stream.height,
                                 str(stream.time_base),str(stream.average_rate)]).encode())
            h.update(hashlib.sha256(stream.codec_context.extradata or b"").digest())
            for pkt in container.demux(stream):
                if pkt.size:
                    h.update(json.dumps([pkt.pts,pkt.dts,pkt.duration,pkt.size]).encode())
                    h.update(bytes(pkt))
    return h.hexdigest()


# ComfyUI invalidates the entire downstream graph on any timeline edit.
# Keep only validated CPU samples, keyed by actual prefix bytes and the resident engine.
_cache=OrderedDict()
_lock=Lock()
_BUDGET=256 << 20


def remembered(key, value=None):
    with _lock:
        if value is None:
            if key in _cache:
                _cache.move_to_end(key)
                return _cache[key][1]
            return None
        video, pcm, av, job=value
        size=sum(t.numel()*t.element_size() for t in (video,pcm,av["audio_scaled"],av["audio_scale"]))
        if size <= _BUDGET:
            _cache[key]=(size,value)
            while sum(row[0] for row in _cache.values()) > _BUDGET:
                _cache.popitem(last=False)


def scene_config(base, row, r, i):
    cfg=dict(base, frames=r["end"]-r["start"], prompt=row["prompt"], seed=(base["seed"]+i) % (1<<64))
    if i:
        cfg.update(history_frames=r["start"]+r["overlap"],prefix_frames=r["overlap"])
    return cfg


def append_pcm(parts, wav, ticks, overlap):
    """Keep the decoder's 40 Hz clock across cuts. Never pad an interior clip."""
    hop=800  # 32 kHz / 40 Hz
    if wav.shape != (1,2,ticks*hop) or not 0 <= overlap < ticks:
        raise ValueError("音频采样点与 H3 原生时间步不符")
    start=overlap*hop
    if parts:
        # Crossfade 25 ms inside the shared audio. Use the next decoder's
        # context for the last tick to avoid its predecessor's right edge.
        if start < 2*hop or parts[-1].shape[-1] < 2*hop:
            raise ValueError("接续区不足两个音频时间步")
        tail=wav[...,start-2*hop:start]
        fade=torch.linspace(0,1,hop,dtype=wav.dtype,device=wav.device)
        prev=parts[-1]
        mix=torch.lerp(prev[...,-2*hop:-hop],tail[...,:hop],fade)
        parts[-1]=torch.cat((prev[...,:-2*hop],mix,tail[...,hop:]),dim=-1)
    parts.append(wav[...,start:])


def generate(server, story, base, engine, call, read_refs, interrupt):
    if base["audio"]!="generate":
        raise ValueError("逐段音视频接续须将 audio_mode 设为 generate，独立音轨作为参考")
    p=story["timing"]
    video, sound, pcm, stages=[],[],[],[]
    last_v=last_av=None
    for i,(r,row,part) in enumerate(zip(p["ranges"],story["plan"],story["parts"],strict=True)):
        interrupt()
        cfg=scene_config(base,row,r,i)
        refs=read_refs(part)
        fingerprint=digest(refs)
        v=a=0
        raw=None
        if i:
            v,a=span(cfg["history_frames"],cfg["frames"],r["overlap"])
            raw=prefix(last_v,last_av,v,a)
        key=(server["url"],engine,json.dumps(cfg,sort_keys=True),fingerprint,hashlib.sha256(raw or b"").digest())
        entry=remembered(key)
        logging.info("Tela D2-C Generate %d/%d, frames=%d, references=%d, cache=%s",
                     i+1,len(p["ranges"]),cfg["frames"],len(refs),entry is not None)
        if entry is None:
            (samples,audio,av,_),job=call(server,cfg,refs,prefix=raw,engine=engine,native_pcm=True)
            if audio["sample_rate"] != 32000 or job["video_decodes"]!=0:
                raise RuntimeError("音频采样率或视频解码计数异常")
            entry=(samples["samples"],audio["waveform"],av,job)
        x,wav,av,job=entry
        if i:
            verify(x,av,raw,v,a)
        remembered(key,entry)
        video.append(x[:,:,v:])
        sound.append(av["audio_scaled"][...,a:])
        append_pcm(pcm,wav,av["audio_scaled"].shape[-1],a)
        stages.append(dict(config=cfg,av=av,fingerprint=fingerprint))
        last_v,last_av=x,av
    x=protocol.video_tensor(torch.cat(video,dim=2),p["frames"])
    full=dict(audio_scaled=torch.cat(sound,dim=-1),audio_scale=last_av["audio_scale"])
    protocol.check_audio(full,p["frames"])
    decoded=torch.cat(pcm,dim=-1)[0].t()
    waveform=protocol.align_pcm(decoded,32000,p["frames"],"generate").t().unsqueeze(0).contiguous()
    if waveform.shape!=(1,2,tick(p["frames"],32000)):
        raise RuntimeError("拼接音频长度异常")
    context=dict(server=server,config=base,job=job,timing=p,stages=stages,parts=story["parts"],positive=None)
    return ({"samples":x},dict(waveform=waveform,sample_rate=32000),context,
            {"samples":full["audio_scaled"]/full["audio_scale"],"type":"audio"},None)


def refine(server,context,x,config,call,read_refs,interrupt):
    p=context["timing"]
    engine=context["job"]["engine_id"]
    x=protocol.video_tensor(x,p["frames"])
    result=[]
    prev=prev_av=None
    for i,(r,stage,part) in enumerate(zip(p["ranges"],context["stages"],context["parts"],strict=True)):
        interrupt()
        refs=read_refs(part)
        if digest(refs)!=stage["fingerprint"]:
            raise RuntimeError(f"第 {i+1} 段参考已改变，请重新生成")
        cfg=scene_config(config,stage["config"],r,i)
        start=r["start"]//17*5
        local=x[:,:,start:start+cfg["frames"]//17*5+2]
        latent=protocol.refine_payload(local,stage["av"],cfg["frames"])
        raw=None
        v=0
        if i:
            v,a=span(cfg["history_frames"],cfg["frames"],r["overlap"])
            raw=prefix(prev,prev_av,v,a)
        logging.info("Tela D2-C Refine %d/%d",i+1,len(p["ranges"]))
        out,job=call(server,cfg,refs,latent=latent,prefix=raw,engine=engine)
        prev=out["samples"]
        if job["video_decodes"]!=0:
            raise RuntimeError("意外中间视频解码")
        if i:
            verify(prev,None,raw,v,a)
        prev_av=stage["av"]
        result.append(prev[:,:,v:])
    return {"samples":protocol.video_tensor(torch.cat(result,dim=2),p["frames"])}
