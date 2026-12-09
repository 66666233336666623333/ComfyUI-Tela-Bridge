import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

import { assetEditor, connectAgent, picked, enabled, ends } from "./segment_tools.js";

import { enhanceEditor } from "./prompt_enhance.js";
import { migrate, constrain, showPresets } from "./frame_presets.js";

const TYPE = "TelaBridgeTimeline";
const LIMIT = 168;
const css = `
.tela-timeline {--accent:#70dfc2; --muted:#b6c7ce; background:#132129; color:#eef6fa; border-radius:10px; height:100%; width:100%; box-sizing:border-box; padding:14px; display:flex; flex-direction:column; gap:10px; overflow:auto; font:14px/1.4 system-ui,sans-serif; color-scheme:dark}
.tela-timeline * {box-sizing:border-box}
.tela-timeline :is(input,textarea,select,button) {font:inherit; color:inherit; min-width:0; border:1px solid #42535d; border-radius:6px; padding:6px 9px; background:#20313b; outline:none}
.tela-timeline :is(input,textarea,select):focus {border-color:var(--accent)}
.tela-timeline textarea {width:100%; resize:vertical; background:#0f1b23; line-height:1.5; display:block; user-select:text; min-height:80px}
.tela-timeline a {color:var(--accent); text-decoration:underline; text-underline-offset:3px; white-space:nowrap}
.tela-timeline button {cursor:pointer; white-space:nowrap}
.tela-timeline button:disabled {opacity:.4; cursor:default}
.tela-timeline button:hover:enabled {border-color:var(--accent)}
.tela-timeline [aria-pressed=true] {background:#215c54; border-color:var(--accent); color:#cdfff1}
.tela-timeline .tl-row {display:flex; align-items:center; gap:8px; flex-wrap:wrap}
.tela-timeline .tl-grid {display:grid; grid-template-columns: minmax(62px,.65fr) 1.6fr 1.6fr 1.3fr .9fr; gap:9px}
.tela-timeline .tl-grid :is(input,select) {display:block; width:100%; margin-top:5px}
.tela-timeline .tl-wide {flex:1}
.tela-timeline .tl-muted,.tela-timeline label {font-size:13px; color:var(--muted)}
.tela-timeline .tl-grid label {min-width:0}
.tela-timeline .tl-grid label :is(input,select) {font-size:14px; color:white; padding-inline:5px}
.tela-timeline {container-type:inline-size}
@container (max-width:690px) {.tela-timeline .tl-grid {grid-template-columns: .7fr 1.5fr 1.5fr}.tela-timeline .tl-grid label:nth-child(4) {grid-column:1/3}}
.tela-timeline .tl-time {font-size:23px; font-weight:650; font-variant-numeric:tabular-nums; color:var(--accent)}
.tela-timeline .tl-info {padding:9px 11px; background:#1b303b; border-radius:7px}
.tela-timeline .tl-warn {color:#ffd493; font-size:13px}
.tela-timeline .tl-tabs {display:flex; gap:6px; overflow-x:auto; flex-shrink:0; padding-bottom:5px; scrollbar-width:thin}
.tela-timeline .tl-tabs button {min-width:48px; font-variant-numeric:tabular-nums}
.tela-timeline .tl-tabs .tl-empty {border-style:dashed; color:#edbb80}
.tela-timeline .tl-pics {display:grid; grid-template-columns:repeat(9,minmax(0,1fr)); gap:5px}
.tela-timeline .tl-pics button {padding:6px 0}
.tela-timeline [data-k=prompt] {flex:1 0 160px; min-height:140px}
.tela-timeline [data-k=common] {height:90px; flex-shrink:0}
.tela-timeline .tl-rule {border-top:1px solid #3a515a;padding-top:10px}
.tela-timeline strong {font-weight:650}
.tela-timeline > :not(textarea) {flex-shrink:0}
.tela-timeline .tl-strip {display:flex;gap:6px;overflow-x:auto;min-height:24px;align-items:center;font-size:13px;color:var(--muted);margin-top:6px}
.tela-timeline .tl-chip {display:flex;align-items:center;gap:4px;background:#1d373f;border:1px solid #345560;border-radius:6px;padding:4px;flex-shrink:0}
.tela-timeline .tl-chip img {width:50px;height:50px;object-fit:contain}
.tela-timeline .tl-chip span {max-width:220px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.tela-timeline .tl-chip button {padding:2px 6px}
.tela-timeline [data-k=library] {max-width:100%;width:130px}
.tela-timeline .tl-presets select {color:#eef6fa;margin-left:6px;max-width:100%}
.tela-timeline .ts-check,.tela-selector .ts-check {appearance:auto!important;accent-color:#59dcc1;width:17px;height:17px;flex:none;margin:0 3px;cursor:pointer;padding:0}
.tela-timeline .ts-off {background:#18252e;border-color:#38505e}
.tela-timeline .ts-off :is(img,span),.tela-selector .ts-off :is(img,.ts-name) {opacity:.48}
.tela-timeline [data-k=manage] {background:#215c54;color:#ddfff8;border-color:#54ad9d;font-weight:600}
.tela-selector {box-sizing:border-box;width:min(940px,94vw);max-height:92vh;overflow:auto;padding:18px 22px;border:1px solid #496471;border-radius:14px;background:#132129;color:#eef6fa;font:14px/1.45 system-ui,sans-serif;color-scheme:dark;box-shadow:0 18px 90px #0009}
.tela-selector::backdrop {background:#020b12b8}
.tela-selector .ts-bar {display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.tela-selector h2 {font-size:19px;margin:0;flex:1}
.tela-selector .ts-tip,.tela-selector .ts-note {font-size:13px;color:#b5cbd4;margin:8px 0 12px}
.tela-selector .ts-note {margin:10px 0 6px}
.tela-selector .ts-count,.tela-selector .ts-number {color:#86e1ca;font-variant-numeric:tabular-nums}
.tela-selector .ts-error {margin-top:8px;color:#ffd493}
.tela-selector :is(button,select) {font:inherit;border:1px solid #425963;background:#20353f;color:#eef6fa;border-radius:6px;padding:6px 10px;min-width:0;cursor:pointer}
.tela-selector .ts-bar button:first-of-type {background:#22594f;border-color:#458f83}
.tela-selector :is(button,select):hover:enabled {border-color:#70dfc2}
.tela-selector :disabled {opacity:.35;cursor:default}
.tela-selector .ts-slot {display:grid;grid-template-columns:24px 64px 46px minmax(90px,1fr) 62px minmax(120px,21%) 60px 34px;gap:10px;align-items:center;border-top:1px solid #314651;padding:5px 0}
.tela-selector .ts-name {white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tela-selector .tl-thumb,.tela-selector .ts-empty {width:44px;height:40px;object-fit:contain;border-radius:5px;background:#0c171e}
.tela-selector .ts-empty {display:grid;place-items:center;color:#78929c}
.tela-selector .ts-slot strong {font-size:13px;font-weight:600}
@media(max-width:710px){.tela-selector .ts-slot{grid-template-columns:23px 58px 46px minmax(80px,1fr) 55px;gap:6px}.tela-selector .ts-select{grid-column:2/4}.tela-selector .ts-slot button {padding:4px}}
.tela-enhance {width:min(570px,94vw)}
.tela-enhance label {display:block;margin:12px 0;color:#bdd1d9;font-size:13px}
.tela-enhance :is(input,textarea,select) {display:block;width:100%;margin-top:5px;box-sizing:border-box;color:#eef6fa;font:14px/1.5 system-ui;border:1px solid #465e68;background:#101e26;border-radius:6px;padding:8px;resize:vertical}
.tela-enhance .ts-bar {justify-content:flex-end;margin-top:14px}
.tela-enhance details {border-top:1px solid #38515c;margin:14px 0;padding-top:12px}
.tela-enhance summary {cursor:pointer;color:#8be9d2;font-weight:600}
.tela-enhance .te-actions {display:flex;align-items:center;gap:10px;flex-wrap:wrap;color:#b5cbd4;font-size:13px}
.tela-enhance textarea:focus {outline:1px solid #70dfc2}
.tela-timeline [data-k=settings] {font-size:18px;padding:2px 8px}
.tela-timeline [data-k=minus]:enabled {color:#ffc7b7;border-color:#805b50}
.tela-timeline [data-k=family] {color:var(--accent);font-weight:650}
.tela-timeline [hidden] {display:none!important}
`;

function el(tag, cls, text) {
    const item = document.createElement(tag);
    if (cls) item.className = cls;
    if (text != null) item.textContent = text;
    return item;
}

function install(node) {
    if (node._telaTimeline) return;
    const source = node.widgets?.find(w => w.name === "timeline_data");
    if (!source) return;
    source.hidden = true;
    const root = el("div", "tela-timeline");
    // Only static markup is used here. User-provided prompts go into textarea.value.
    root.innerHTML = `
        <div class="tl-row"><button data-k="agent" title="局域网 Agent 自动直连，点击暂停">Agent 连接中</button><a data-k="guide" target="_blank" rel="noopener noreferrer">使用手册 ↗</a><strong class="tl-wide">成片时长</strong><span class="tl-time" data-k="duration">计算中</span><span class="tl-muted">24 fps</span></div>
        <div class="tl-grid">
          <label>段数<input data-k="count" type="number" min="1" max="168" step="1"></label>
          <label>默认段长<select data-k="segment_frames"></select></label>
          <label>默认重叠<select data-k="overlap_frames"></select></label>
          <label>接续方式<select data-k="window_blend"><option value="pin">固定尾段 pin</option><option value="warmup">预热 warmup</option><option value="average">融合 average</option><option value="auto">自动 auto</option></select></label>
          <label>位置编码<select data-k="window_rope"><option value="local">local</option><option value="global">global</option></select></label>
        </div>
        <div class="tl-info"><div data-k="summary"></div><div class="tl-muted">上限 2878 帧 ≈ 119.92 秒 · 最多 168 窗 · 重叠计入单段</div><div data-k="notice" class="tl-warn"></div><div data-k="warning" class="tl-warn"></div></div>
        <label>公共提示词 · 每段自动继承，仅写全片共同设定</label>
        <textarea data-k="common" aria-label="公共提示词" placeholder="固定人物、环境、画面风格……"></textarea>
        <div class="tl-row tl-rule"><strong class="tl-wide" data-k="current"></strong>
          <button data-k="prev">上一段</button><button data-k="next">下一段</button>
          <button data-k="plus" title="在末尾增加一段，优先恢复曾收起的内容">＋ 段</button>
          <button data-k="minus" title="删除当前段，后续段落前移，不会删除素材文件">删除本段</button>
          <button data-k="undoDelete" hidden>撤销删除</button>
        </div>
        <div class="tl-tabs" data-k="tabs"></div>
        <div class="tl-row tl-presets"><label>本段时长<select data-k="frames"></select></label>
          <label>与上段重叠<select data-k="scene_overlap"></select></label>
        </div>
        <div class="tl-row"><span class="tl-wide tl-muted" data-k="range"></span>
          <button data-k="left" title="连同选图和提示词向前移动">前移</button>
          <button data-k="right" title="连同选图和提示词向后移动">后移</button>
          <button data-k="duplicate">复制本段</button>
        </div>
        <div class="tl-row" data-k="controlRow" hidden><span data-k="family"></span>
          <select data-k="control" aria-label="素材控制方式"><option value="references">原生分窗多参</option><option value="independent">逐段音视频接续</option><option value="keyframes">首尾帧</option></select>
          <span class="tl-wide tl-muted" data-k="controlHint"></span></div>
        <div class="tl-row"><strong class="tl-wide" data-k="refTitle">本段参考图</strong><span class="tl-muted" data-k="photos"></span>
          <button data-k="manage" hidden>管理参考</button><button data-k="inherit">沿用上段选图</button><button data-k="clear">全关</button>
        </div>
        <div class="tl-pics" data-k="pics"></div>
        <div data-k="assets" hidden>
          <div class="tl-row"><select data-k="kind" aria-label="素材类型"><option value="image">本段图片</option><option value="video">首段视频 · 静音</option><option value="audio">全片音频</option></select>
          <select class="tl-wide" data-k="library" aria-label="选择已有素材"></select>
          <button data-k="refresh" title="刷新 input 文件列表">刷新</button><button data-k="browse">上传素材</button>
          <input type="file" data-k="upload" hidden></div>
          <div class="tl-strip" data-k="strip"></div><div class="tl-warn" data-k="fileError"></div>
        </div>
        <div class="tl-row"><strong class="tl-wide">本段提示词</strong>
          <select data-k="enhancer" aria-label="提示词增强方式"><option value="off">增强关闭</option><option value="local">本地 LLM</option><option value="api">外部 API</option></select>
          <button data-k="settings" title="提示词增强设置" aria-label="提示词增强设置">⚙</button><button data-k="enhance">增强本段</button>
          <span class="tl-warn" role="status" data-k="enhanceStatus"></span>
        </div>
        <textarea data-k="prompt" aria-label="本段提示词" placeholder="本段发生什么？可使用 &lt;Picture 1&gt; 等选通器编号，不需要分隔符。"></textarea>
        <div data-k="validation" class="tl-warn" role="status"></div>
        <div class="tl-muted" data-k="hint"></div>`;
    const get = key => root.querySelector('[data-k="' + key + '"]');
    get("guide").href = new URL("./Tela-H3.html", import.meta.url).href;
    const params = ["count", "segment_frames", "overlap_frames", "window_blend", "window_rope"];
    const local = () => data.media_mode === "files";
    const independent = () => local() && data.continuation === "independent";
    const keyed = () => local() && data.control_mode === "keyframes";
    const frameIds = row => ends.filter(k=>enabled(row[k])).map((_,i)=>i+1);
    let family = "", deleted;
    const blank = () => local() ? {prompt:"", images:[]} : {prompt:"", pictures:[]};
    let revision = 0;
    let data, index = 0, result, serial = 0, timer, lastValue, disposed = false;
    const active = () => data.scenes[index];
    const num = n => String(n + 1).padStart(2, "0");
    const secs = n => (n / 24).toFixed(3);
    const tabText = i => "第 " + num(i) + " 段";

    function commit() {
        deleted = null;
        get("undoDelete").hidden = true;
        revision++;
        lastValue = JSON.stringify(data);
        source.value = lastValue;
        source.callback?.(lastValue);
        node.setDirtyCanvas(true, true);
        app.graph.change();
    }

    function showRange() {
        const r = result?.ranges[index];
        get("range").textContent = r ? secs(r.start) + "–" + secs(r.end) + " 秒 · 新增 " +
            r.new + " 帧" + (index && result.independent ? " · 锁定 " + r.overlap + " 帧" : index && result.mixed ? " · 原生窗重叠 " + r.native_overlaps.join("/") + " 帧" : "") : "等待排期";
    }

    function preview() {
        const ticket = ++serial;
        clearTimeout(timer);
        result = null;
        showRange();
        get("summary").textContent = "正在校验分段时间…";
        get("duration").textContent = "—";
        get("warning").textContent = "";
        timer = setTimeout(async () => {
            try {
                const values = Object.fromEntries(params.map(k => [k, data[k]]));
                values.continuation = data.continuation || "native";
                values.scenes = data.scenes.slice(0,data.count).map(({frames,overlap_frames}) => ({frames,overlap_frames}));
                const response = await api.fetchApi("/tela_bridge/timeline/preview", {
                    method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(values)
                });
                const plan = await response.json();
                if (ticket !== serial || disposed) return;
                if (!response.ok || plan.error) throw new Error(plan.error || "无法计算时间轴");
                result = plan;
                get("duration").textContent = (plan.output / 24).toFixed(3) + " 秒";
                get("summary").textContent = plan.output + " 帧 · 不裁帧 · " + (plan.independent ? data.count + " 段 · 音视频前缀锁定" : data.count === 1 ? "单段，按显存自动分窗" :
                    data.count + " 段 / " + plan.window_count + " 窗 · 每窗 " + plan.windows.window_frames + " 帧" +
                    (plan.max_count ? " · 最多 " + plan.max_count + " 段" : ""));
                const notes = [];
                if (plan.mixed && !plan.independent) notes.push("段长不同，所选重叠用于计算成片，固定宽度推理窗的实际重叠见本段明细");
                if (plan.ranges.at(-1).new < 24) notes.push("末段仅新增 " + secs(plan.ranges.at(-1).new) + " 秒");
                if (plan.output > 864) notes.push("长片可能超出显存、内存或超时限制");
                get("warning").textContent = notes.join("。");
                showRange();
            } catch (err) {
                if (ticket !== serial || disposed) return;
                get("summary").textContent = "请检查时间设置";
                get("warning").textContent = err.message;
            }
        }, 100);
    }

    function validate() {
        const empty = [];
        const bad = [];
        for (let i = 0; i < data.count; i++) {
            const scene = data.scenes[i];
            const text = data.common_prompt + "\n" + scene.prompt;
            if (!scene.prompt.trim()) empty.push(i + 1);
            const selected = keyed() ? frameIds(scene) : local() ? picked(scene) : scene.pictures;
            if ((keyed() && /<(?:Audio|Video)\s*\d+>/i.test(text)) ||
                [...text.matchAll(/<Audio\s+(\d+)>/gi)].some(m=>!enabled(independent() ? scene.audio : data.audio) || m[1]!=="1") ||
                text.includes("||") || [...text.matchAll(/<Picture\s+(\d+)>/gi)].some(m => !selected.includes(+m[1])) ||
                [...text.matchAll(/<Video\s+(\d+)>/gi)].some(m=>!enabled(scene.video) || m[1]!=="1"))
                bad.push(i + 1);
            const tab = get("tabs").children[i];
            tab.classList.toggle("tl-empty", !scene.prompt.trim());
            tab.title = scene.prompt.slice(0,100) || "待填写";
        }
        get("validation").textContent = empty.length ? "待填提示词 · 第 " + empty.slice(0,10).join("、") + " 段" +
            (empty.length > 10 ? " 等 " + empty.length + " 段" : "") :
            bad.length ? "检查未勾选的素材、引用编号或多余的分隔符 · 第 " + bad.slice(0,10).join("、") + " 段" : "";
    }

    function photos() {
        const ids = keyed() ? frameIds(active()) : local() ? picked(active()) : active().pictures;
        get("controlRow").hidden = !local();
        get("family").textContent = family || "模型自动";
        get("control").value = keyed() ? "keyframes" : independent() ? "independent" : "references";
        for (const key of ["window_blend","window_rope"]) get(key).disabled = independent();
        get("control").disabled = family === "FL2VA";
        get("controlHint").textContent = family === "FL2VA" ? "仅首尾帧或纯文本 · 多参已停用" :
            keyed() ? "实验模式 · 已停用多参，建议使用 FL2VA" : independent() ? "每段独立选图、静音视频和声音 · 需 generate" : "每段独立选图 · 视频仅限首段";
        get("assets").hidden = !local();
        get("pics").hidden = local();
        get("manage").hidden = !local();
        get("refTitle").textContent = keyed() ? "本段首尾帧" : local() ? "本段参考选通" : "本段参考图";
        get("manage").textContent = keyed() ? "管理首尾帧" : "管理参考";
        get("inherit").textContent = keyed() ? "沿用上段尾帧" : "沿用上段选图";
        get("inherit").disabled = !index || (keyed() && !enabled(data.scenes[index-1].last_frame));
        get("clear").textContent = local() ? "取消选图" : "全关";
        if (local()) files.show();
        Array.from(get("pics").children).forEach((b,i) => b.setAttribute("aria-pressed", String(ids.includes(i + 1))));
        get("photos").textContent = keyed() ? "已启用 " + ids.length + " / 2" : local() ? "启用图片 " + ids.length + " / 9" + (enabled(active().video) ? " · 视频" : "") : ids.length ? "已选图 " + ids.join("、") : "纯文本";
        get("clear").disabled = !ids.length;
        validate();
    }

    function select(i) {
        index = Math.min(Math.max(i, 0), data.count - 1);
        get("current").textContent = tabText(index) + " / " + data.count;
        for (const k of ["prev", "left", "inherit"]) get(k).disabled = index === 0;
        for (const k of ["next", "right"]) get(k).disabled = index === data.count - 1;
        if (!independent() && data.scenes[0].video) {
            if (index===0) get("right").disabled = true;
            if (index===1) get("left").disabled = true;
        }
        showPresets(get, data, index);
        get("prompt").placeholder = keyed() ? "可写纯文本。按首、尾启用顺序引用 <Picture 1>、<Picture 2>。" :
            local() ? "请用当前段已勾选的槽号，如图 3 写 <Picture 3>，视频写 <Video 1>，声音写 <Audio 1>。" : "按选通器编号填写本段提示词。";
        get("plus").disabled = data.count >= LIMIT;
        get("minus").disabled = data.count <= 1;
        get("duplicate").disabled = data.scenes.length >= LIMIT;
        const tabs = get("tabs");
        Array.from(tabs.children).forEach((t,j) => t.setAttribute("aria-pressed", String(j === index)));
        const tab = tabs.children[index];
        tabs.scrollLeft = tab.offsetLeft - tabs.firstChild.offsetLeft - (tabs.clientWidth - tab.offsetWidth)/2;
        get("prompt").value = active().prompt;
        get("prompt").scrollTop = 0;
        photos();
        showRange();
    }

    function render(i) {
        for (const key of params) get(key).value = data[key];
        get("common").value = data.common_prompt;
        get("tabs").replaceChildren();
        for (let j=0; j<data.count; j++) {
            const tab = el("button", "", num(j));
            tab.onclick = () => select(j);
            get("tabs").append(tab);
        }
        get("hint").textContent = data.scenes.length > data.count ?
            "已收起 " + (data.scenes.length - data.count) + " 段，增大段数即可恢复。仅展开的段参与生成。" :
            keyed() ? "首帧位于本段起点（含重叠），尾帧位于本段最后一帧。帧图提供生成引导，重叠区会影响相邻段。" :
            independent() ? "本段可同时选图、视频和音频。视频取画面，声音单独选择。重叠已包含在段长内。" :
            local() ? "每段独立勾选，取消勾选会保留素材。提示词使用固定槽号，视频仅限首段。" :
            "图号按参考选通器的输出编号。缩减段数会保留内容，重新增加即可恢复。";
        select(i);
        preview();
    }

    function resize(n, focus = false) {
        if (!Number.isInteger(n) || n < 1 || n > LIMIT) {
            get("count").value = data.count;
            get("validation").textContent = "段数须为 1 至 168 的整数，本次未更改。";
            return;
        }
        while (data.scenes.length < n) data.scenes.push(blank());
        data.count = n;
        checkBounds();
        commit();
        render(focus ? n - 1 : index);
    }

    function move(delta) {
        const to = index + delta;
        [data.scenes[index], data.scenes[to]] = [data.scenes[to], data.scenes[index]];
        checkBounds();
        commit();
        select(to);
        preview();
    }

    function checkBounds() {
        get("notice").textContent = constrain(data);
    }
    function refreshTime() {
        checkBounds();
        showPresets(get, data, index);
        commit();
        preview();
    }
    for (const [key,field] of [["frames","frames"],["scene_overlap","overlap_frames"]]) {
        get(key).onchange = e => {
            if (e.target.value === "") delete active()[field];
            else active()[field] = Number(e.target.value);
            refreshTime();
        };
    }
    get("count").onchange = e => resize(e.target.valueAsNumber);
    for (const key of params.slice(1)) {
        get(key).onchange = e => {
            data[key] = key.endsWith("_frames") ? Number(e.target.value) : e.target.value;
            refreshTime();
        };
    }
    get("common").oninput = e => { data.common_prompt = e.target.value; commit(); validate(); };
    get("prompt").oninput = e => { active().prompt = e.target.value; commit(); validate(); };
    get("plus").onclick = () => resize(data.count + 1, true);
    get("minus").onclick = () => {
        if (data.count <= 1) return;
        const backup = {raw:lastValue,index};
        app.graph.beforeChange?.();
        try {
            data.scenes.splice(index,1);
            data.count--;
            checkBounds();
            commit();
            render(index);
            deleted = backup;
            get("undoDelete").hidden = false;
        } finally { app.graph.afterChange?.(); }
    };
    get("undoDelete").onclick = () => {
        if (!deleted) return;
        const backup = deleted;
        data = JSON.parse(backup.raw);
        get("notice").textContent = "";
        commit();
        render(backup.index);
    };
    get("prev").onclick = () => select(index - 1);
    get("next").onclick = () => select(index + 1);
    get("left").onclick = () => move(-1);
    get("right").onclick = () => move(1);
    get("duplicate").onclick = () => {
        const copy = JSON.parse(JSON.stringify(active()));
        if (!independent()) delete copy.video;
        data.scenes.splice(index + 1, 0, copy);
        data.count++;
        checkBounds();
        commit();
        render(index + 1);
    };
    const idsKey = () => local() ? "images" : "pictures";
    get("inherit").onclick = () => {
        if (keyed()) active().first_frame = structuredClone(data.scenes[index-1].last_frame);
        else active()[idsKey()] = structuredClone(data.scenes[index-1][idsKey()]);
        commit();
        photos();
    };
    get("clear").onclick = () => {
        if (local()) return files.selectAll(false,true);
        active().pictures = []; commit(); photos();
    };
    const files = assetEditor(get, () => ({data, row:active(), index, revision}), () => {commit();select(index);});
    function setControl(value) {
        files.close();
        // Never leave enabled sources hidden behind a different selector.
        const perScene = data.scenes.slice(0,data.count).some((row,i) => enabled(row.audio) || (i && row.video));
        if (value === "references" && perScene) {
            value = "independent";
            get("notice").textContent = "保留逐段素材。切回原生分窗前，请关闭各段音频，移除第二段起的视频并核对提示词。";
        } else {
            get("notice").textContent = "";
        }
        const av = family !== "FL2VA" && value === "independent";
        data.control_mode = family === "FL2VA" ? "keyframes" : av ? "references" : value;
        data.continuation = av ? "independent" : "native";
        if (av) {
            data.window_blend = "pin";
            data.window_rope = "local";
            if (enabled(data.audio)) {
                for (const row of data.scenes.slice(0,data.count)) row.audio ??= structuredClone(data.audio);
                data.audio = {path:typeof data.audio==="string"?data.audio:data.audio.path,enabled:false};
                get("notice").textContent="全片音频已转入空的分段音频槽，请核对每段。";
            }
        }
        commit();
        render(index);
    }
    get("control").onchange = e => setControl(e.target.value);
    // Only migrate the factory pair on a deliberate family switch. Never
    // rewrite custom LoRAs, inactive slots, steps or imported graphs.
    function switchTurbo(old, next, config) {
        const presets = {
            Ref2VA: ["minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors", 8],
            FL2VA: ["minimax_h3_fl2v_turbo_4step_v1.3_768p_comfyui_bf16.safetensors", 4]
        };
        if (!presets[old] || !presets[next]) return;
        const gen = node.getOutputNodes?.(0)?.find(n=>n.comfyClass==="TelaBridgeStoryGenerate");
        const stack = gen?.getInputNode?.(0);
        if (stack?.comfyClass!=="TelaBridgeLoRAStack" || stack.getInputNode?.(0)!==config) return;
        const widget = (n,k) => n.widgets?.find(w=>w.name===k);
        const name = widget(stack,"name_1"), steps = widget(gen,"steps");
        if (!widget(stack,"enabled_1")?.value || name?.value!==presets[old][0] ||
            steps?.value!==presets[old][1] || widget(gen,"sampler")?.value!=="lcm" ||
            !name.options?.values?.includes?.(presets[next][0])) {
            get("notice").textContent = "已保留自定义配置，请核对加速 LoRA、采样器与步数。";
            return;
        }
        name.value = presets[next][0];
        steps.value = presets[next][1];
        get("notice").textContent = "已切换首槽 Turbo 和一采 " + steps.value + " 步，请核对其他槽与音频。";
        app.graph.change();
    }
    function syncModel() {
        if (disposed || !data || !local() || root.inert || !node.graph || source.value !== lastValue) return;
        const slot = node.inputs.findIndex(p=>p.name==="model_info");
        let config = slot < 0 ? null : node.getInputNode?.(slot);
        if (!config) {
            // Older saved graphs only have the server path through the generator.
            config = node.getOutputNodes?.(0)?.find(n=>n.comfyClass==="TelaBridgeStoryGenerate")?.getInputNode?.(0);
        }
        for (let i=0; config && config.comfyClass!=="TelaBridgeConfigure" && i<24; i++) config=config.getInputNode?.(0);
        const widget = name => String(config?.widgets?.find(w=>w.name===name)?.value || "").trim();
        const model = widget("remote_model") || widget("model");
        const next = /fl2va/i.test(model) ? "FL2VA" : /ref2va/i.test(model) ? "Ref2VA" : "";
        if (next===family) return;
        const old = family;
        family = next;
        if (next==="FL2VA" && !keyed()) setControl("keyframes");
        else if (old==="FL2VA" && next==="Ref2VA") setControl("references");
        else photos();
        switchTurbo(old,next,config);
    }
    function snapshot() {
        if (disposed || root.inert || node.graph !== app.graph || source.value !== lastValue ||
            get("prompt").matches(":focus") && get("prompt").value !== active().prompt ||
            get("count").valueAsNumber !== data.count) throw new Error("请先在页面完成当前编辑");
        return {node:node.id, revision, data};
    }
    const closeEnhancer = enhanceEditor(get, () => {
        snapshot();
        return {index, revision, prompt:active().prompt, common:data.common_prompt, range:result?.ranges[index]};
    }, text => {
        app.graph.beforeChange?.();
        try {
            active().prompt = text;
            get("prompt").value = text;
            commit();
            validate();
        } finally { app.graph.afterChange?.(); }
    });
    const agent = connectAgent(get,snapshot,msg=>{
        snapshot();
        if (msg.op!=="apply" || msg.revision!==revision) throw new Error("编辑冲突，请重新读取");
        if (family==="FL2VA" && msg.data.control_mode!=="keyframes") throw new Error("FL2VA 禁止多参");
        app.graph.beforeChange?.();
        try {
            data=msg.data;
            commit();
            render(index);
        } finally {app.graph.afterChange?.();}
        return {revision};
    });
    for (let n=1; n<=9; n++) {
        const button = el("button", "", "图 " + n);
        button.onclick = () => {
            const ids = active().pictures;
            active().pictures = ids.includes(n) ? ids.filter(x => x !== n) : [...ids, n].sort((a,b) => a-b);
            commit();
            photos();
        };
        get("pics").append(button);
    }

    function restore() {
        if (disposed || source.value === lastValue) return;
        try {
            const saved = JSON.parse(source.value);
            if (typeof saved.common_prompt !== "string" || saved.version !== 1 || !Number.isInteger(saved.count) || saved.count < 1 || saved.count > LIMIT ||
                !Array.isArray(saved.scenes) || saved.scenes.length < saved.count || saved.scenes.length > LIMIT ||
                saved.scenes.some(s => typeof s?.prompt !== "string" || !Array.isArray(saved.media_mode==="files" ? s.images : s.pictures)))
                throw new Error("分段数据无效");
            revision++;
            get("notice").textContent = "";
            if (migrate(saved)) {
                get("notice").textContent = "旧秒数已转为最近的合法帧档，请核对时长后另存。" + constrain(saved);
                source.value = JSON.stringify(saved);
            }
            data = saved;
            deleted = null;
            get("undoDelete").hidden = true;
            family = "";
            lastValue = source.value;
            root.inert = false;
            render(index);
        } catch {
            serial++;
            clearTimeout(timer);
            lastValue = undefined;
            root.inert = true;
            get("warning").textContent = "无法读取时间轴，已保留原数据。请重新载入工作流。";
        }
    }
    for (const event of ["pointerdown", "keydown", "wheel", "dblclick"]) root.addEventListener(event, e => e.stopPropagation());
    const dom = node.addDOMWidget("timeline_editor", "tela-timeline", root, {
        serialize:false, hideOnZoom:false, getMinHeight:() => 670
    });
    dom.serialize = false;
    // Comfy's property panel may assign its own column width to a selected widget.
    // This canvas editor always spans the node. The DOM host applies its margins.
    Object.defineProperty(dom, "width", {
        configurable:true, get:() => node.size[0], set:() => {}
    });
    const mountAgent = () => {
        if (!disposed && node.graph === app.graph) agent.mount();
    };
    node._telaTimeline = {restore, syncModel, mountAgent};
    const draw = node.onDrawForeground;
    node.onDrawForeground = function (...args) {
        syncModel();
        return draw?.apply(this,args);
    };
    node.setSize([Math.max(650, node.size[0]), Math.max(1020, node.size[1])]);
    const before = node.onConfigure;
    node.onConfigure = function (...args) {
        const ret = before?.apply(this,args);
        queueMicrotask(restore);
        return ret;
    };
    const added = node.onAdded;
    node.onAdded = function (...args) {
        const ret = added?.apply(this,args);
        if (disposed) {
            disposed = false;
            lastValue = undefined;
            restore();
        }
        queueMicrotask(mountAgent);
        return ret;
    };
    const removed = node.onRemoved;
    node.onRemoved = function (...args) {
        closeEnhancer();
        agent.unmount();
        files.close();
        disposed = true;
        serial++;
        clearTimeout(timer);
        return removed?.apply(this,args);
    };
    restore();
    queueMicrotask(mountAgent);
}

app.registerExtension({
    name: "TelaBridge.Timeline",
    setup() { document.head.append(el("style", "", css)); },
    nodeCreated(node) { if (node.comfyClass === TYPE) install(node); },
    afterConfigureGraph() {
        for (const node of app.graph._nodes) {
            node._telaTimeline?.restore();
            node._telaTimeline?.syncModel();
            node._telaTimeline?.mountAgent();
        }
    },
});
