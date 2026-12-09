// 24 fps. Both lengths and overlaps have residue 5, so every advance is a multiple of 17.
const lengths = Array.from({length:15}, (_,i) => 107 + 17*i);
const overlaps = w => lengthsOfContext.filter(f => f < w);
const lengthsOfContext = Array.from({length:19}, (_,i) => 22 + 17*i);
const label = f => f + " 帧 · " + (f/24).toFixed(3) + " 秒";
const nearest = (values, seconds) => {
    if (!Number.isFinite(seconds)) throw Error("时间设置无效");
    return values.reduce((a,b) => Math.abs(b-seconds*24) < Math.abs(a-seconds*24) ? b : a);
};

export function migrate(d) {
    if ("segment_frames" in d || "overlap_frames" in d) return false;
    d.segment_frames = nearest(lengths, d.segment_seconds);
    d.overlap_frames = nearest(overlaps(d.segment_frames), d.overlap_seconds);
    delete d.segment_seconds;
    delete d.overlap_seconds;
    for (const s of d.scenes) {
        if (s.seconds != null) s.frames = nearest(lengths, s.seconds);
        delete s.seconds;
    }
    return true;
}

// Recheck both neighbours after moving, duplicating, shortening or restoring a scene.
export function constrain(d) {
    const max = d.segment_frames - 17;
    const changed = [];
    if (d.overlap_frames > max) {
        d.overlap_frames = max;
        changed.push("默认");
    }
    for (let i=1; i<d.count; i++) {
        const row = d.scenes[i];
        const limit = boundary(d, i) - 17;
        if ((row.overlap_frames ?? d.overlap_frames) > limit) {
            row.overlap_frames = limit;
            changed.push("第 " + (i+1) + " 段");
        }
    }
    return changed.length ? changed.join("、") + "重叠已降至可用上限，请核对。" : "";
}

const boundary = (d,i) => Math.min(d.scenes[i].frames ?? d.segment_frames,
                                   d.scenes[i-1].frames ?? d.segment_frames);

function options(select, values, selected, inherited) {
    const entries = values.map(f => new Option(label(f), String(f)));
    if (inherited != null && values.includes(inherited))
        entries.unshift(new Option("默认 · " + label(inherited), ""));
    select.replaceChildren(...entries);
    select.value = selected ?? "";
    select.title = select.selectedOptions[0]?.textContent ?? "档位无效";
}

export function showPresets(get, d, i) {
    const row = d.scenes[i];
    options(get("segment_frames"), lengths, d.segment_frames);
    options(get("overlap_frames"), overlaps(d.segment_frames), d.overlap_frames);
    get("overlap_frames").disabled = d.count === 1;
    options(get("frames"), lengths, row.frames, d.segment_frames);
    const overlap = get("scene_overlap");
    overlap.disabled = !i;
    if (!i) {
        overlap.replaceChildren(new Option("首段无重叠", ""));
        overlap.title = "首段无重叠";
    } else {
        options(overlap, overlaps(boundary(d,i)), row.overlap_frames, d.overlap_frames);
    }
}
