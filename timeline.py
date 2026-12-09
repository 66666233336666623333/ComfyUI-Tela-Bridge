"""Frame-exact H3 timelines and compatibility with older seconds-based API graphs."""
from decimal import Decimal
import json
import math

if __package__:
    from . import storyboard, timing
else:
    import storyboard
    import timing

LIMIT = 168
DEFAULT = json.dumps(dict(version=1, count=2, segment_frames=141, overlap_frames=56,
                          window_blend="pin", window_rope="local", common_prompt="",
                          scenes=[dict(prompt="", pictures=[]) for _ in range(2)]))


def _seconds(data, key, minimum, maximum):
    n = data.get(key)
    if type(n) not in (int, float) or not minimum <= n <= maximum or not math.isfinite(n):
        raise ValueError(f"{'重叠' if key == 'overlap_seconds' else '单段时长'}须在 {minimum} 至 {maximum} 秒之间")
    return Decimal(str(n))


def _fit(frames, n, requested, stride):
    # F, W = 17k+5. A legal hop is 17m and leaves at least 22 frames of context.
    # Exactly n windows requires W+(n-2)H < F <= W+(n-1)H.
    candidates = []
    for hop in range(17, frames, 17):
        lo = max(hop + 22, frames - (n - 1) * hop)
        hi = frames - (n - 2) * hop - 17
        if lo > hi:
            continue
        window = min(hi, max(requested, lo))
        last_hop = frames - window - (n - 2) * hop
        cost = abs(window - requested) + abs(hop - stride) + abs(hop - last_hop)
        candidates.append((cost, abs(window - requested), window, hop))
    if not candidates:
        raise ValueError(f"总长不足以排入 {n} 个窗口。请增加单段秒数、减少重叠或减少段数")
    return min(candidates)[2:]


def _individual(data, durations, overlap):
    n = len(durations)
    if n == 1:
        p = timing.plan(float(durations[0]), 1, 0, data["window_blend"], data["window_rope"])
        return dict(p, window_count=1, ranges=[dict(start=0,end=p["output"],overlap=0,new=p["output"])],
                    max_count=None, adjusted=False)
    if data["window_blend"] != "pin":
        raise ValueError("逐段独立时长需要固定尾段 pin，请先切换接续方式")
    if any(s <= overlap for s in durations):
        raise ValueError("每段时长都须大于重叠秒数")
    targets, total = [], Decimal(0)
    for i, s in enumerate(durations):
        total += s - (overlap if i else 0)
        targets.append(timing._frames(total))
    target = targets[-1]
    if target > timing.MAX_FRAMES:
        raise ValueError("逐段合计超过 2878 帧（约 119.92 秒）")
    frames = timing._cover(target)
    ends = [5 + 17*((t-5+8)//17) for t in targets[:-1]] + [frames]
    window = ends[0]
    if window < 39:
        raise ValueError("独立时长的首段需要至少 39 帧的原生窗口，请增加首段秒数")
    limit = (window-22)//17
    owners, starts, ranges = [0], [0], [dict(start=0,end=window,overlap=0,new=window)]
    for i in range(1, n):
        prev, end = ends[i-1], ends[i]
        units = (end-prev)//17
        if units < 1 or min(end,target) <= prev:
            raise ValueError(f"第 {i+1} 段没有可用的新画面，请增加本段时长或减少重叠")
        count = (units+limit-1)//limit
        base, extra = divmod(units,count)
        for j in range(count):
            starts.append(starts[-1] + 17*(base + int(j < extra)))
            owners.append(i)
        start = starts[-count]
        stop = min(end,target)
        ranges.append(dict(start=start,end=stop,overlap=prev-start,new=stop-prev))
    if len(starts)>LIMIT or starts[-1]+window != frames:
        raise ValueError("原生分窗超过 168 窗或无法覆盖片尾")
    windows = dict(window_frames=window,window_overlap=window-starts[1],window_blend="pin",
                   window_rope=data["window_rope"])
    report = (f"{n} 段 · {len(starts)} 个原生窗 · 成片 {target/24:.3f} 秒 · {target} 帧 · 24 fps\n"
              f"每窗 {window} 帧，pin · H3 采样 {frames} 帧，末尾裁 {frames-target} 帧")
    return dict(frames=frames,output=target,windows=windows,window_count=len(starts),ranges=ranges,
                starts=starts,owners=owners,max_count=None,adjusted=False,report=report)


LENGTHS = range(107, 346, 17)  # 17n+5 in the inclusive 4–15 s output range, 24 fps.


def _preset(value, choices, label):
    if type(value) is not int or value not in choices:
        raise ValueError(f"{label}须为 {choices[0]}–{choices[-1]} 帧的 17n+5 档位")
    return value


def _native(data, scenes):
    """The logical cuts are exact. The installed Tela sampler uses a fixed physical width."""
    n = data["count"]
    if "segment_seconds" in data or "overlap_seconds" in data or any("seconds" in r for r in scenes):
        raise ValueError("时间轴不能混用秒数和帧档")
    default = _preset(data.get("segment_frames"), LENGTHS, "默认段长")
    shared = _preset(data.get("overlap_frames"), range(22, default, 17), "默认重叠")
    rows = scenes[:n] + [{} for _ in range(n-len(scenes))]
    lengths = [default if row.get("frames") is None else _preset(row["frames"], LENGTHS, f"第 {i} 段")
               for i, row in enumerate(rows, 1)]
    independent = data.get("continuation") == "independent"
    if data.get("continuation", "native") not in ("native", "independent"):
        raise ValueError("未知接续模式")
    if independent and (data["window_blend"] != "pin" or data["window_rope"] != "local"):
        raise ValueError("逐段音视频接续只支持 pin 和 local")
    width = lengths[0]
    blend = data["window_blend"]
    mixed = any(length != width for length in lengths)
    if mixed and blend != "pin":
        raise ValueError("不同段长须使用固定尾段 pin，避免融合改动已完成的画面")
    ranges = [dict(start=0, end=width, overlap=0, new=width, native_overlaps=[])]
    starts, owners = [0], [0]
    for i in range(1, n):
        length = lengths[i]
        chosen = rows[i].get("overlap_frames")
        overlap = _preset(shared if chosen is None else chosen, range(22, min(length, lengths[i-1]), 17),
                          f"第 {i+1} 段与上段的重叠")
        end = ranges[-1]["end"]
        new = length - overlap
        if independent:
            starts.append(end-overlap)
            owners.append(i)
            ranges.append(dict(start=end-overlap, end=end+new, overlap=overlap, new=new, native_overlaps=[overlap]))
            continue
        # Every physical hop is a multiple of 17. Reserve at least 22 frames for context.
        remaining = new
        actual = []
        while remaining:
            hop = min(remaining, width - 22)
            starts.append(starts[-1] + hop)
            owners.append(i)
            actual.append(width - hop)
            remaining -= hop
        ranges.append(dict(start=end-overlap, end=end+new, overlap=overlap, new=new, native_overlaps=actual))
    total = ranges[-1]["end"]
    regular = not mixed and len({row["overlap"] for row in ranges[1:]}) <= 1
    limit = min(LIMIT, 1 + (timing.MAX_FRAMES-width)//ranges[1]["new"]) if regular and n > 1 else None
    if total > timing.MAX_FRAMES or len(starts) > LIMIT:
        hint = f"，当前档位最多可排 {limit} 段" if limit else ""
        raise ValueError(f"合计 {total} 帧，超出 2878 帧或 168 窗上限{hint}")
    windows = dict(window_frames=width if n > 1 else 0, window_overlap=width-starts[1] if n > 1 else 0,
                   window_blend=blend, window_rope=data["window_rope"])
    report = (f"{n} 段 · {total} 帧 · {total/24:.3f} 秒 · 24 fps · 不裁帧\n"
              + (f"{len(starts)} 个原生窗，每窗 {width} 帧 · {blend}" if n > 1 else "单段，按显存自动分窗"))
    p = dict(frames=total, output=total, windows=windows, window_count=len(starts), ranges=ranges,
             max_count=limit, mixed=mixed, report=report, adjusted=False)
    if independent:
        p.update(independent=True, windows=dict(window_frames=0,window_overlap=0,window_blend="pin",window_rope="local"),
                 report=f"{n} 段独立音视频接续 · {total} 帧 · {total/24:.3f} 秒 · 24 fps · 重叠只保留一次")
    elif not regular:
        p.update(starts=starts, owners=owners)
    return p


def layout(data):
    if not isinstance(data, dict):
        raise ValueError("时间轴参数无效")
    n = data.get("count")
    if type(n) is not int or not 1 <= n <= LIMIT:
        raise ValueError(f"段数须为 1 至 {LIMIT} 的整数")
    blend, rope = data.get("window_blend"), data.get("window_rope")
    if blend not in ("pin", "average", "warmup", "auto") or rope not in ("local", "global"):
        raise ValueError("未知的融合方式或位置编码")
    scenes = data.get("scenes", [])
    if not isinstance(scenes,list) or any(not isinstance(row,dict) for row in scenes[:n]):
        raise ValueError("无效分段列表")
    if ("segment_frames" in data or "overlap_frames" in data or
            any("frames" in row or "overlap_frames" in row for row in scenes[:n])):
        return _native(data, scenes[:n])
    seconds = _seconds(data, "segment_seconds", .05, 119.92)
    overlap = _seconds(data, "overlap_seconds", 0, 119.91)
    if any(row.get("seconds") is not None for row in scenes[:n]):
        if len(scenes)<n:
            raise ValueError("段数与时间轴内容不符")
        durations = [seconds if row.get("seconds") is None else _seconds(row,"seconds",.05,119.92)
                     for row in scenes[:n]]
        return _individual(data,durations,overlap)
    if n > 1 and overlap >= seconds:
        raise ValueError("重叠必须小于单段时长")
    stride = seconds - overlap
    max_count = 1
    if stride > 0:
        for k in range(2, LIMIT + 1):
            if timing._frames(seconds + (k - 1) * stride) > timing.MAX_FRAMES:
                break
            max_count = k
    if n > max_count:
        raise ValueError(f"成片超出 2878 帧（约 119.92 秒），当前时长与重叠最多可排 {max_count} 段")
    p = timing.plan(float(seconds), n, float(overlap), blend, rope)
    frames, target = p["frames"], p["output"]
    w = p["windows"]
    adjusted = False
    if n == 1:
        window, starts = frames, [0]
    else:
        window = w["window_frames"]
        hop = window - w["window_overlap"]
        if p["window_count"] != n:
            window, hop = _fit(frames, n, window, hop)
            w.update(window_frames=window, window_overlap=window - hop)
            adjusted = True
        starts = [i * hop for i in range(n - 1)] + [frames - window]
    ranges, end = [], 0
    for start in starts:
        stop = min(start + window, target)
        if not start <= end < stop:
            raise ValueError("存在无新增画面的段，请调整时长或重叠")
        ranges.append(dict(start=start, end=stop, overlap=end-start, new=stop-end))
        end = stop
    summary = f"{n} 段 · 成片 {target / 24:.3f} 秒 · {target} 帧 · 24 fps\nH3 采样 {frames} 帧，末尾裁 {frames-target} 帧"
    summary += (f"\n每窗 {window} 帧 · {blend} · {rope}" if n > 1 else "\n单段，后台按显存自动规划")
    if adjusted:
        summary += "\n已调整原生窗口长度或步长，确保每段对应一窗"
    return dict(p, window_count=n, ranges=ranges, max_count=max_count, report=summary, adjusted=adjusted)


def _decode(raw):
    if not isinstance(raw, str) or len(raw) > 16 * 1024 * 1024:
        raise ValueError("时间轴数据缺失或过大")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("时间轴数据损坏，请重新打开工作流") from exc
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("不支持的时间轴版本")
    p = layout(data)
    scenes, common = data.get("scenes"), data.get("common_prompt")
    n = data["count"]
    if not isinstance(scenes, list) or not n <= len(scenes) <= LIMIT or not isinstance(common, str):
        raise ValueError("段数与时间轴内容不符，或公共提示词无效")
    beats = []
    for i, row in enumerate(scenes[:n], 1):
        if not isinstance(row, dict) or not isinstance(row.get("prompt"), str) or not isinstance(row.get("pictures"), list):
            raise ValueError(f"第 {i} 段缺少提示词或图片列表")
        beats.append((row["prompt"], row["pictures"]))
    return p, beats, common


def expand(p, logical):
    if "owners" not in p:
        return logical
    plan = [dict(logical[i], start_frame=start) for i,start in zip(p["owners"],p["starts"])]
    if sum(len(beat["prompt"].encode()) for beat in plan) > 1 << 20:
        raise ValueError("展开后的提示词合计超过 1 MiB")
    return plan


def report(p):
    lines = [p["report"]]
    for i, row in enumerate(p["ranges"], 1):
        if "native_overlaps" in row:
            actual = " / ".join(map(str, row["native_overlaps"])) or "0"
            lines.append(f"{i:02}   {row['start']/24:.3f}–{row['end']/24:.3f} 秒 · 段长 {row['end']-row['start']} 帧"
                         f" · 重叠 {row['overlap']} 帧 · 新增 {row['new']} 帧 · 原生窗重叠 {actual} 帧")
            continue
        lines.append(f"{i:02}   {row['start']/24:.2f}–{row['end']/24:.2f} 秒 · 重叠 {row['overlap']/24:.2f} 秒 · 新增 {row['new']/24:.2f} 秒")
    return "\n".join(lines)


def validate(raw):
    p, beats, common = _decode(raw)
    expand(p, storyboard.compile_beats(len(beats), beats, common, 9)[0])


def compile_story(raw, refs):
    p, beats, common = _decode(raw)
    plan, mapping = storyboard.compile_plan(dict(p, window_count=len(beats)), beats, common, refs)
    plan = expand(p, plan)
    if len(plan) == 1:
        # A one-shot request uses the ordinary server path with a physically filtered gallery.
        photos = [r for r in refs if r[1][2].startswith("image/")]
        audio = [r for r in refs if r[1][2].startswith("audio/")]
        refs = tuple([photos[i-1] for i in plan[0]["pictures"]] + audio)
    return dict(timing=p, plan=plan, references=refs), report(p), mapping
