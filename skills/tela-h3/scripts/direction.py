"""Local directing notes. Timing comes from Bridge, never from a second scheduler."""
import re

TIMING = {"count", "window_blend", "window_rope", "segment_frames", "overlap_frames"}
ROW = {"frames", "overlap_frames"}
LINE = re.compile(r"<d>\s*(?:\[[^\]]+\]\s*)?(.*?)</d>", re.I | re.S)
SPEAKER = re.compile(r"\((S[0-9]+)\)")


def schedule(data, patch):
    """Project a partial editor patch onto /preview without sending media or prompts."""
    if not isinstance(patch, dict) or set(patch) - TIMING - {"scenes", "common_prompt", "audio", "control_mode", "continuation"}:
        raise ValueError("请使用统一时间轴的帧档 patch，不支持秒数或自定义字段")
    payload = {key: patch.get(key, data.get(key)) for key in TIMING}
    payload["continuation"] = patch.get("continuation", data.get("continuation", "native"))
    n = payload["count"]
    changes = patch.get("scenes", {})
    if type(n) is not int or not 1 <= n <= 168 or not isinstance(changes, dict):
        raise ValueError("count 须为 1–168 的整数，scenes 须为段号对象")
    rows = [{k: v for k, v in row.items() if k in ROW} for row in data["scenes"][:n]]
    rows.extend({} for _ in range(n - len(rows)))
    for key, fields in changes.items():
        if not isinstance(key, str) or not re.fullmatch(r"[1-9][0-9]{0,2}", key) or int(key) > n:
            raise ValueError(f"段号 {key} 不在 1–{n} 内")
        if not isinstance(fields, dict) or set(fields) - ROW - {
                "images", "image_slots", "video", "audio", "first_frame", "last_frame", "prompt"}:
            raise ValueError(f"第 {key} 段存在无效字段，请使用帧档")
        rows[int(key)-1].update({k: v for k, v in fields.items() if k in ROW})
    return dict(payload, scenes=rows)


def enabled(entry):
    return bool(entry) and (isinstance(entry, str) or entry["enabled"])


def inspect_prompts(data, scenes, warnings):
    common = data.get("common_prompt", "")
    if re.search(r"<d>|<Picture\s|<Video\s|<Audio\s|\[Shot\s|\d+:\d{2}", common, re.I):
        warnings.append("公共词含对白、镜头、时间码或局部素材，逐段核对是否应移入正文。")
    seen_prompts, seen_lines = {}, {}
    for i, (row, shot) in enumerate(zip(data["scenes"], scenes), 1):
        if data.get("control_mode") == "keyframes":
            shot["anchors"] = {key: pos for key, pos in
                               (("first_frame", shot["span"][0]), ("last_frame", shot["span"][1]-1))
                               if enabled(row.get(key))}
        else:
            slots = [j for j, entry in enumerate(row.get("images", []), 1) if enabled(entry)]
            shot["pictures"] = {str(slot): j for j, slot in enumerate(slots, 1)}
            if data.get("continuation") == "independent":
                shot["video"] = enabled(row.get("video"))
                shot["audio"] = enabled(row.get("audio"))
        prompt = row["prompt"].strip()
        if prompt in seen_prompts:
            warnings.append(f"第 {i} 段与第 {seen_prompts[prompt]} 段正文相同，检查是否会重复动作。")
        seen_prompts[prompt] = i
        for line in LINE.findall(prompt):
            text = line.strip()
            if text in seen_lines:
                warnings.append(f"第 {i} 段对白与第 {seen_lines[text]} 段重复，确认是否有意复述。")
            seen_lines[text] = i


def has_line(body, speaker, text):
    """Bind each quoted line to the closest preceding speaker in the same beat."""
    previous = 0
    for match in LINE.finditer(body):
        labels = SPEAKER.findall(body, previous, match.start())
        if labels and labels[-1] == speaker and match[1].strip() == text:
            return True
        previous = match.end()
    return False


def check_cues(cues, scenes, data, warnings):
    if not isinstance(cues, list):
        raise ValueError("cues 须为事件数组")
    for index, cue in enumerate(cues, 1):
        if not isinstance(cue, dict) or set(cue) - {"scene", "kind", "start", "end", "speaker", "text"}:
            raise ValueError(f"事件 {index} 字段错误")
        i, a, b = (cue.get(k) for k in ("scene", "start", "end"))
        kind = cue.get("kind")
        if (any(type(k) is not int for k in (i, a, b)) or not 1 <= i <= len(scenes)
                or kind not in ("action", "sound", "dialogue")):
            raise ValueError(f"事件 {index} 需要有效段号、类型和整数帧")
        lower, upper = scenes[i-1]["new"]
        if not lower <= a < b <= upper:
            raise ValueError(f"第 {i} 段事件 {index} [{a},{b}) 超出新增区 [{lower},{upper})")
        if kind != "dialogue":
            continue
        text, speaker = cue.get("text"), cue.get("speaker")
        if not all(isinstance(s, str) and s.strip() for s in (text, speaker)):
            raise ValueError(f"对白事件 {index} 需要 speaker 和 text")
        if data is not None:
            body = data["scenes"][i-1]["prompt"]
            if not has_line(body, speaker, text):
                warnings.append(f"第 {i} 段对白 {index} 请逐字核对台词和说话人。")
        if len(re.findall(r"[\u3400-\u9fff]", text)) * 6 > b-a:
            warnings.append(f"第 {i} 段对白 {index} 按每秒约 4 个汉字估算语速偏快，另留换气时间。")


def report(timing, data=None, cues=None):
    """All ranges use the same exclusive end. Window positions are returned by Bridge."""
    scenes, warnings = [], []
    width = timing["windows"]["window_frames"]
    for i, r in enumerate(timing["ranges"], 1):
        start, end = r["start"], r["end"]
        new = end - r["new"]
        scenes.append(dict(scene=i, span=[start, end], carry=[start, new], new=[new, end],
                           local_new=[new-start, end-start], new_seconds=[round(f/24, 3) for f in (new, end)],
                           new_duration_seconds=round((end-new)/24, 3),
                           windows=[] if width else None))
        if r["new"] < 24:
            warnings.append(f"第 {i} 段新增不足一秒，优先延续状态，避免完整对白。")
    if timing.get("independent"):
        for s in scenes:
            s["windows"] = [dict(span=s["span"], local_new=s["local_new"])]
    elif width:
        starts = timing.get("starts", [s["span"][0] for s in scenes])
        owners = timing.get("owners", range(len(scenes)))
        previous_end = 0
        for start, owner in zip(starts, owners, strict=True):
            end = start + width
            scenes[owner]["windows"].append(dict(span=[start, end], local_new=[previous_end-start, width]))
            previous_end = end
        for s in scenes:
            if len(s["windows"]) > 1:
                warnings.append(f"第 {s['scene']} 段有 {len(s['windows'])} 个推理窗复用同一正文，"
                                "单次对白、动作或声响可能重复，建议调整分段。")
    if data is not None:
        inspect_prompts(data, scenes, warnings)
    if cues is not None:
        check_cues(cues, scenes, data, warnings)
    return dict(fps=24, interval="[start,end)", scenes=scenes, warnings=warnings)
