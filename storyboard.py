"""Compile global selector IDs into an ordered per-window picture bank for Tela."""
import re

PICTURE = re.compile(r"<Picture\s+(\d+)>", re.IGNORECASE)


def compile_plan(timing, beats, common, refs):
    images = sum(file[2].startswith("image/") for _, file in refs)
    audio = sum(file[2].startswith("audio/") for _, file in refs)
    if images > 9 or audio > 1 or images + audio != len(refs):
        raise ValueError("逐窗选图支持 0–9 张图片和一路全局音频。请关闭视频槽，参考视频可使用普通分窗工作流")
    return compile_beats(timing["window_count"], beats, common, images)


def compile_beats(count, beats, common, images):
    if not count or count != len(beats):
        raise ValueError(f"时长规划为 {count or '自动'} 窗，已设置 {len(beats)} 窗。请检查单段时长、段数与重叠")
    plan, lines = [], []
    for index, (prompt, ids) in enumerate(beats, 1):
        if any(type(i) is not int or not 1 <= i <= images for i in ids) or len(set(ids)) != len(ids):
            raise ValueError(f"第 {index} 窗选择了不存在或重复的图片，选通器当前提供 {images} 张")
        if not prompt.strip():
            raise ValueError(f"第 {index} 窗缺少提示词")
        text = "\n\n".join(part.strip() for part in (common, prompt) if part.strip())
        if "||" in text or "\0" in text or len(text.encode()) > 65536:
            raise ValueError(f"第 {index} 窗提示词过长或含有分段符。每窗单独填写，无需 ||")
        local = {num: n for n, num in enumerate(ids, 1)}

        def replace(match):
            num = int(match[1])
            if num not in local:
                raise ValueError(f"第 {index} 窗提到未勾选的 <Picture {num}>，请核对公共提示词与本窗选图")
            return f"<Picture {local[num]}>"

        plan.append(dict(prompt=PICTURE.sub(replace, text), pictures=list(ids)))
        mapping = "、".join(f"{num}→{n}" for num, n in local.items()) or "纯文本"
        lines.append(f"第 {index} 窗  {mapping}  ·  {prompt.strip().splitlines()[0][:32]}")
    if sum(len(beat["prompt"].encode()) for beat in plan) > 1 << 20:
        raise ValueError("分段提示词总长度超过 1 MiB")
    return plan, "图片编号 · 选通器 → 窗内\n" + "\n".join(lines)


def verify(plan, windows):
    if len(plan) != len(windows):
        raise RuntimeError("Tela 返回的实际窗数与分段计划不一致")
    anchors = sorted({b[k]["frame"] for b in plan for k in ("first_frame","last_frame") if k in b})
    for i, (beat, row) in enumerate(zip(plan, windows), 1):
        in_window = []
        if anchors:
            begin = row["video_begin"] // 5 * 17
            end = begin + (row["video_len"] - 2) // 5 * 17 + 5
            in_window = [f for f in anchors if begin <= f < end]
            if row.get("keyframe_indices") != in_window:
                raise RuntimeError(f"第 {i} 窗首尾帧位置未通过校验")
        image_rows = row.get("image_rows", -1)
        if (row.get("pictures") != beat["pictures"] or row.get("text_rows", 0) <= 0
                or row.get("video", False) != beat.get("video", False)
                or ("start_frame" in beat and row.get("video_begin") != beat["start_frame"] // 17 * 5)
                or image_rows < 0 or bool(image_rows) != bool(beat["pictures"] or beat.get("video") or in_window)):
            raise RuntimeError(f"第 {i} 窗文本或图片条件与请求不符，请检查 Tela 服务版本与日志")
