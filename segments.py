"""File-backed scene plans. Scene picture numbers are local and one-based."""
import copy
import json
from pathlib import Path
import os
import re

if __package__:
    from . import storyboard, timeline
else:
    import storyboard
    import timeline

EXT = {"image": {".png", ".jpg", ".jpeg", ".webp", ".bmp"},
       "video": {".mp4", ".mov", ".mkv", ".webm", ".avi"},
       "audio": {".wav", ".flac", ".mp3", ".m4a", ".ogg"}}
FIELDS = {"count", "segment_frames", "overlap_frames", "segment_seconds", "overlap_seconds",
          "window_blend", "window_rope", "common_prompt", "audio", "control_mode", "continuation"}
SCENE = {"frames", "overlap_frames", "prompt", "seconds", "images", "video", "audio", "first_frame", "last_frame"}
DEFAULT = json.dumps({**json.loads(timeline.DEFAULT), "media_mode":"files",
                      "scenes":[{"prompt":"", "images":[]} for _ in range(2)]})


def parse(raw):
    if not isinstance(raw, str) or len(raw) > 16 << 20:
        raise ValueError("时间轴内容过大或缺失")
    try:
        d=json.loads(raw)
    except (ValueError, RecursionError) as e:
        raise ValueError("时间轴 JSON 无效") from e
    if not isinstance(d,dict) or type(d.get("version")) is not int or d["version"]!=1:
        raise ValueError("时间轴版本不支持")
    if d.get("media_mode","legacy") not in ("legacy","files"):
        raise ValueError("未知参考模式")
    return d


def name_check(name,kind):
    if (not isinstance(name,str) or not name or len(name)>512 or any(c in name for c in "\\:\0")
            or any(p in ("",".","..") or p.endswith((" ",".")) or getattr(os.path, "isreserved", lambda _: False)(p)
                   for p in name.split("/")) or Path(name).suffix.lower() not in EXT[kind]):
        raise ValueError(f"无效的 {kind} 素材，须使用 input 下的相对文件名")


def resolve(root,name,kind):
    name_check(name,kind)
    root=Path(root).resolve()
    path=(root/name).resolve()
    if not path.is_relative_to(root) or not path.is_file() or path.suffix.lower() not in EXT[kind]:
        raise ValueError(f"素材不存在或超出 input 目录：{name}")
    return path


def slot(entry, kind):
    """Bare paths in existing graphs remain enabled. Empty slots keep their indices."""
    if entry is None or entry == "":
        return None, False
    if isinstance(entry, str):
        path, enabled = entry, True
    elif isinstance(entry, dict) and set(entry) == {"path", "enabled"} and type(entry["enabled"]) is bool:
        path, enabled = entry["path"], entry["enabled"]
    else:
        raise ValueError("素材槽须为文件名、空值或含 path 和布尔 enabled 的对象")
    name_check(path, kind)
    return path, enabled


def change_slots(row, updates):
    if not isinstance(updates, dict) or not isinstance(row.get("images"), list):
        raise ValueError("image_slots 须按 1 至 9 的槽号修改")
    images = row["images"]
    for key, value in updates.items():
        if not isinstance(key, str) or not re.fullmatch("[1-9]", key):
            raise ValueError("图片槽号须为 1 至 9")
        idx = int(key) - 1
        while len(images) <= idx:
            images.append(None)
        if type(value) is bool:
            path, _ = slot(images[idx], "image")
            if not path:
                raise ValueError(f"图片槽 {key} 为空，须先选择文件")
            value = {"path": path, "enabled": value}
        slot(value, "image")
        images[idx] = value


def patch(data, changes):
    if not isinstance(changes,dict) or set(changes)-FIELDS-{"scenes"}:
        raise ValueError("未知的时间轴修改字段")
    d=copy.deepcopy(data)
    rows=changes.get("scenes",{})
    if not isinstance(rows,dict):
        raise ValueError("scenes 应为以段号为键的对象")
    d.update({k:v for k,v in changes.items() if k!="scenes"})
    n=d.get("count")
    if type(n) is not int or not 1<=n<=timeline.LIMIT:
        raise ValueError("段数超出范围")
    files=d.get("media_mode")=="files"
    if not files and "audio" in changes:
        raise ValueError("旧版时间轴请在上游节点修改音频")
    while len(d["scenes"])<n:
        d["scenes"].append({"prompt":"", "images" if files else "pictures":[]})
    for k,fields in rows.items():
        if not isinstance(k,str) or not re.fullmatch(r"[1-9][0-9]{0,2}",k) or int(k)>n:
            raise ValueError("段号必须是 1 到当前段数之间的整数")
        allowed=SCENE | {"image_slots"} if files else {"prompt","seconds","frames","overlap_frames","pictures"}
        if not isinstance(fields,dict) or set(fields)-allowed:
            raise ValueError(f"第 {k} 段包含不支持的字段")
        row = d["scenes"][int(k)-1]
        if "image_slots" in fields:
            if "images" in fields:
                raise ValueError("同一次更新只能使用 images 或 image_slots 其中一项")
            change_slots(row, fields["image_slots"])
        row.update({name:value for name,value in fields.items() if name != "image_slots"})
    return d


def keyframe_plan(d, p):
    if "segment_frames" not in d or p["frames"] != p["output"]:
        raise ValueError("首尾帧控制需要使用原生帧档工作流")
    n = d["count"]
    files, roles, ids, beats, keys, lines = [], [], {}, [], [], []
    for i, (row, span) in enumerate(zip(d["scenes"], p["ranges"]), 1):
        if set(row)-SCENE or not isinstance(row.get("prompt"), str):
            raise ValueError(f"第 {i} 段内容无效")
        if re.search(r"<(?:video|audio)\s*\d+>", d["common_prompt"]+"\n"+row["prompt"], re.I):
            raise ValueError(f"首尾帧模式不能引用音视频，第 {i} 段请修改提示词")
        entry, labels = {}, []
        for role, pos, label in (("first_frame",span["start"],"首帧"), ("last_frame",span["end"]-1,"尾帧")):
            name, on = slot(row.get(role), "image")
            if not on:
                continue
            if n == 1 or name not in ids:
                files.append((name,"image"))
                roles.append(role if n == 1 else "keyframe")
                ids[name] = len(files)
            entry[role] = dict(picture=ids[name], frame=pos)
            labels.append(f"{label} {pos} · 图 {len(entry)} {Path(name).name}")
        keys.append(entry)
        beats.append((row["prompt"], list(range(1,len(entry)+1))))
        lines.append(f"第 {i} 段  " + ("、".join(labels) or "纯文本"))
    logical,_ = storyboard.compile_beats(n,beats,d["common_prompt"],2)
    for beat, entry in zip(logical,keys):
        beat.update(entry, pictures=[])
    return dict(timing=p, plan=timeline.expand(p,logical), files=files, roles=roles,
                mapping="首尾帧位置从 0 起算，重叠区共用关键帧\n" + "\n".join(lines))


def plan(d, *, single=False):
    p=timeline.layout(d)
    rows=d.get("scenes")
    n=d["count"]
    if not isinstance(rows,list) or not n<=len(rows)<=timeline.LIMIT or not isinstance(d.get("common_prompt"),str):
        raise ValueError("段数、提示词或素材数据无效")
    if p.get("independent"):
        if d.get("control_mode","references") != "references":
            raise ValueError("逐段音视频接续仅支持 Ref2VA 多参")
        if slot(d.get("audio"), "audio")[1]:
            raise ValueError("请把全片音频移到各段的音频槽")
        parts = []
        for i,(row,r) in enumerate(zip(rows,p["ranges"]),1):
            try:
                sub = dict(d, count=1, continuation="native", segment_frames=r["end"]-r["start"],
                           overlap_frames=22, scenes=[row], audio=row.get("audio"))
                parts.append(plan(sub, single=True))
            except ValueError as exc:
                raise ValueError(f"第 {i} 段 · {exc}") from exc
        mapping = "\n".join(f"第 {i} 段  " + part["mapping"].replace("第 1 段  ","").replace("全片音频","本段音频")
                            for i,part in enumerate(parts,1))
        return dict(timing=p,parts=parts,plan=[s["plan"][0] for s in parts],
                    files=list(dict.fromkeys(f for s in parts for f in s["files"])),mapping=mapping)
    if d.get("control_mode") == "keyframes":
        return keyframe_plan(d, p)
    if d.get("control_mode","references") != "references":
        raise ValueError("未知素材控制模式")
    ids, beats, mappings, lines = {}, [], [], []
    video = None
    audio, audio_on = slot(d.get("audio"), "audio")
    for i,row in enumerate(rows[:n],1):
        if not isinstance(row,dict) or not isinstance(row.get("prompt"),str):
            raise ValueError(f"第 {i} 段缺少提示词")
        if set(row)-SCENE or not isinstance(row.get("images"),list) or len(row["images"])>9:
            raise ValueError(f"第 {i} 段只支持时长、提示词、视频和最多 9 张图")
        local, selected, labels, seen = [], [], [], set()
        for position, entry in enumerate(row["images"], 1):
            name, enabled = slot(entry, "image")
            if not name:
                continue
            if name in seen:
                raise ValueError(f"第 {i} 段存在重复图片")
            seen.add(name)
            if not enabled:
                continue
            selected.append(position)
            local.append(ids.setdefault(name, len(ids) + 1))
            labels.append(f"槽 {position}→图 {len(local)} {Path(name).name}")
        clip, enabled = slot(row.get("video"), "video")
        if not single and slot(row.get("audio"), "audio")[1]:
            raise ValueError("本段音频需要切换为逐段音视频接续")
        if clip and i != 1:
            raise ValueError("仅首段支持一路参考视频")
        if enabled:
            video = clip
        text=d["common_prompt"]+"\n"+row["prompt"]
        for a in re.findall(r"<Audio\s+(\d+)>",text,re.I):
            if a != "1" or not audio_on:
                raise ValueError(f"第 {i} 段引用了不可用的音频，请核对全片音频与 <Audio 1>")
        for v in re.findall(r"<Video\s+(\d+)>",text,re.I):
            if v!="1" or not enabled:
                raise ValueError(f"第 {i} 段引用了不可用的视频")
        beats.append((row["prompt"],selected))
        mappings.append(local)
        if enabled:
            labels.append(f"视频 {Path(clip).name}")
        lines.append(f"第 {i} 段  " + ("、".join(labels) or "无图像或视频参考"))
    if not audio_on:
        audio = None
    elif video and not single:
        raise ValueError("首段视频和独立音频不能同时启用，请取消其中一个勾选")
    else:
        lines.append(f"全片音频  {Path(audio).name}")
    logical,_=storyboard.compile_beats(n,beats,d["common_prompt"],9)
    for item,mapping in zip(logical,mappings):
        item["pictures"]=mapping
    physical=timeline.expand(p,logical)
    if video and n>1:
        physical[0]["video"]=True
    files=[(name,"image") for name in ids]
    if video:
        files.append((video,"video"))
    if audio:
        files.append((audio,"audio"))
    return dict(timing=p,plan=physical,files=files,mapping="\n".join(lines))


def track_info(src, kind, name, p):
    import av
    tracks = src.streams.video if kind == "video" else src.streams.audio
    if not tracks:
        raise ValueError(f"素材中缺少 {kind} 轨道")
    stream = tracks[0]
    duration = float(stream.duration * stream.time_base) if stream.duration else (src.duration or 0) / av.time_base
    if not 2 <= duration <= 15:
        raise ValueError(f"{name} 的时长应为 2–15 秒")
    if kind == "video":
        maximum = p["windows"]["window_frames"] or p["frames"]
        if round(duration * 24) > maximum:
            raise ValueError(f"首段参考视频过长，须在 {maximum/24:.3f} 秒内")
    return stream


def inspect_data(d,root):
    if d.get("media_mode")!="files":
        timeline.validate(json.dumps(d,ensure_ascii=False))
        return timeline.layout(d)
    item=plan(d)
    for part in item.get("parts", [item]):
        inspect_part(part,root)
    return item["timing"]


def inspect_part(item,root):
    total=0
    for name,kind in item["files"]:
        path=resolve(root,name,kind)
        total+=path.stat().st_size
        if kind != "image":
            import av
            with av.open(str(path)) as src:
                track_info(src,kind,name,item["timing"])
    if total > (512<<20)-65536:
        raise ValueError("去重后的素材总量超过 512 MiB 上传上限")
    return item["timing"]
