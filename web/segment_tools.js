import { api } from "../../scripts/api.js";

function button(text, handler) {
    const el = document.createElement("button");
    el.type = "button";
    el.textContent = text;
    el.onclick = handler;
    return el;
}

// Each attached timeline registers itself. Its number only selects a tab.
export function connectAgent(get, read, apply) {
    const toggle = get("agent");
    let ws, timer, mounted = false, paused = false, retry = 1000;
    function show(label, title, online = false) {
        toggle.textContent = label;
        toggle.title = title;
        toggle.setAttribute("aria-pressed", String(online));
    }
    function close() {
        clearTimeout(timer);
        const old = ws;
        ws = null;
        old?.close();
    }
    function start() {
        if (!mounted || paused || ws) return;
        clearTimeout(timer);
        const url = new URL(api.apiURL("/tela_bridge/timeline/connect"),location.href);
        url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
        const socket = ws = new WebSocket(url);
        show("Agent 连接中", "正在连接局域网 Agent，点击暂停");
        socket.onmessage = ({data}) => {
            if (ws !== socket) return;
            const msg = JSON.parse(data);
            if (Number.isInteger(msg.editor)) {
                retry = 1000;
                show("Agent #" + msg.editor, "局域网 Agent 可直接读写此时间轴，点击暂停", true);
                return;
            }
            if (!msg.id) return;
            try {
                const result = msg.op === "read" ? read() : apply(msg);
                socket.send(JSON.stringify({id:msg.id,...result}));
            } catch (e) {
                socket.send(JSON.stringify({id:msg.id,error:e.message}));
            }
        };
        socket.onclose = () => {
            if (ws !== socket) return;
            ws = null;
            show("Agent 重连中", "连接中断，正在自动重试，点击暂停");
            timer = setTimeout(start, retry);
            retry = Math.min(retry * 2, 15000);
        };
    }
    toggle.onclick = () => {
        paused = !paused;
        if (paused) {
            close();
            show("Agent 已暂停", "点击恢复局域网 Agent 直连");
        } else {
            retry = 1000;
            start();
        }
    };
    return {
        mount() { mounted = true; start(); },
        unmount() { mounted = false; close(); }
    };
}

export function filePath(entry) {
    return typeof entry === "string" ? entry : entry?.path;
}

export function enabled(entry) {
    return !!filePath(entry) && (typeof entry === "string" || entry.enabled === true);
}

export function picked(row) {
    return row.images.flatMap((entry, i) => enabled(entry) ? [i + 1] : []);
}

function toggle(entry, on) {
    return entry ? {path:filePath(entry), enabled:on} : null;
}

const accept = {image:".png,.jpg,.jpeg,.webp,.bmp",video:".mp4,.mov,.mkv,.webm,.avi",audio:".wav,.mp3,.flac,.ogg,.m4a"};
const labels = {image:"图片",video:"首段视频",audio:"全片音频",first_frame:"首帧",last_frame:"尾帧"};
export const ends = ["first_frame","last_frame"];
const mediaType = kind => ends.includes(kind) ? "image" : kind;

function make(tag, cls, text) {
    const el = document.createElement(tag);
    el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
}

function thumb(name) {
    const parts = name.split("/");
    const query = new URLSearchParams({type:"input",filename:parts.pop(),subfolder:parts.join("/"),preview:"webp;75"});
    const img = make("img","tl-thumb");
    img.alt = "";
    img.src = api.apiURL("/view?" + query);
    return img;
}

export function assetEditor(get, state, save) {
    const strip = get("strip"), picker = get("library"), upload = get("upload");
    let choices, dialog, busy = false;
    const say = text => {
        get("fileError").textContent = text;
        if (dialog) dialog.querySelector(".ts-error").textContent = text;
    };
    const independent = d => d.continuation === "independent";
    const label = (d,k) => independent(d) && k==="audio" ? "本段音频" : independent(d) && k==="video" ? "本段视频" : labels[k];
    const read = (s,kind,i) => kind === "image" ? s.row.images[i] : kind === "audio" && !independent(s.data) ? s.data.audio : s.row[kind];
    const current = s => {
        const now = state();
        return s.data === now.data && s.row === now.row && s.index === now.index;
    };
    function update(s,kind,i,value) {
        if (busy || !current(s)) return say("内容已变动，请重新选择");
        const {row,data,index} = s;
        if (ends.includes(kind)) {
            row[kind] = value;
        } else if (kind === "image") {
            if (i < 0 || i >= 9) return say("每段最多 9 张图片");
            if (value && row.images.some((slot,j) => j !== i && filePath(slot) === filePath(value)))
                return say("本段中已有这张图片");
            while (row.images.length <= i) row.images.push(null);
            row.images[i] = value;
            while (row.images.length && !row.images.at(-1)) row.images.pop();
        } else if (independent(data)) {
            row[kind] = value;
        } else if (kind === "video") {
            if (index !== 0 || (enabled(value) && enabled(data.audio))) return say("视频仅限首段，启用前请取消勾选全片音频");
            row.video = value;
        } else {
            if (enabled(value) && enabled(data.scenes[0].video)) return say("启用全片音频前请取消勾选首段视频");
            data.audio = value;
        }
        save();
    }
    function selectAll(on, imagesOnly=false) {
        if (busy) return;
        const {data,row,index} = state();
        if (data.control_mode==="keyframes") {
            for (const k of ends) if (row[k]) row[k]=toggle(row[k],on);
            save();
            return;
        }
        if (!independent(data) && on && !imagesOnly && index===0 && row.video && enabled(data.audio))
            return say("全片音频已启用，请先取消勾选或单独选择图片");
        row.images = row.images.map(v=>toggle(v,on));
        if (!imagesOnly && (index===0 || independent(data)) && row.video) row.video = toggle(row.video,on);
        if (!imagesOnly && independent(data) && row.audio) row.audio = toggle(row.audio,on);
        save();
    }
    function options(select,kind,entry) {
        select.replaceChildren(new Option(entry ? "从库中更换…" : "从 input 选择…",""));
        for (const name of choices?.[mediaType(kind)] || []) select.add(new Option(name,name));
    }
    async function refresh() {
        try {
            const res = await api.fetchApi("/tela_bridge/timeline/files");
            if (!res.ok) throw new Error("读取 input 素材失败");
            choices = await res.json();
            options(picker,get("kind").value);
            if (dialog) draw();
        } catch(e) { say(e.message); }
    }
    function checkbox(s,kind,i,entry) {
        const check = make("input","ts-check");
        check.type = "checkbox";
        check.disabled = !entry || busy;
        check.checked = enabled(entry);
        check.setAttribute("aria-label","启用 "+kind+"_"+(i+1));
        check.onchange = () => {
            const next = check.checked;
            check.checked = enabled(entry);
            update(s,kind,i,toggle(entry,next));
        };
        return check;
    }
    function vacant(row) {
        return Array.from({length:9},(_,i)=>i).filter(i=>!row.images[i]);
    }
    async function addFiles(s,kind,files,target) {
        if (busy || !files.length) return;
        const slots = target != null ? [target] : kind==="image" ? vacant(s.row) : [0];
        if (files.length>slots.length) return say("可用空槽不足，原选择已保留");
        if (files.some(f=>!accept[mediaType(kind)].split(",").some(ext=>f.name.toLowerCase().endsWith(ext))))
            return say("文件类型不匹配，请重新选择");
        if (!current(s)) return say("段落已切换，请重新选择");
        busy = true;
        const draft = [...s.row.images];
        try {
            let name;
            for (const [j,file] of files.entries()) {
                say("正在上传 "+(j+1)+"/"+files.length);
                const body = new FormData();
                body.append("image",file);
                body.append("type","input");
                body.append("subfolder","TelaBridge/Uploads");
                const res = await api.fetchApi("/upload/image",{method:"POST",body});
                if (!res.ok) throw new Error("素材上传失败，请检查文件类型和大小");
                const f = await res.json();
                name = [f.subfolder,f.name].filter(Boolean).join("/").replaceAll("\\","/");
                if (kind === "image") {
                    if (draft.some((v,k)=>k!==slots[j] && filePath(v)===name)) throw new Error("本段中已有这张图片");
                    while (draft.length <= slots[j]) draft.push(null);
                    draft[slots[j]] = name;
                }
            }
            if (!current(s) || s.revision !== state().revision) throw new Error("段落已变动，请从 input 重新选择上传的文件");
            busy = false;
            if (kind==="image") { s.row.images=draft; save(); }
            else update(s,kind,0,name);
            await refresh();
        } catch(e) { say(e.message+"。本次没有替换槽位。"); }
        finally { busy=false; }
    }
    function choose(kind,target) {
        if (busy) return;
        const s = state();
        (dialog || get("assets")).append(upload);
        upload.multiple = kind==="image" && target==null;
        upload.accept = accept[mediaType(kind)];
        upload.value = "";
        upload.onchange = () => addFiles(s,kind,[...upload.files],target);
        upload.click();
    }
    function slotRow(s,kind,i,number) {
        const entry = read(s,kind,i), name = filePath(entry);
        const line = make("div","ts-slot");
        line.dataset.slot = kind+"_"+(i+1);
        if (entry && !enabled(entry)) line.classList.add("ts-off");
        const id = kind==="image" ? "图 "+(i+1) : label(s.data,kind);
        const title = make("span","ts-name",name ? name.split("/").pop() : "未选择");
        title.title = name || "";
        const select = make("select","ts-select");
        select.setAttribute("aria-label","选择 "+line.dataset.slot);
        options(select,kind,entry);
        select.onchange = () => {
            const value=select.value;
            select.value="";
            if (value) update(s,kind,i,value);
        };
        const del = button("×",()=>update(s,kind,i,null));
        del.disabled = !entry;
        del.setAttribute("aria-label","移除 "+line.dataset.slot);
        line.append(checkbox(s,kind,i,entry), make("strong","",id),
            name && mediaType(kind)==="image" ? thumb(name) : make("span","ts-empty",mediaType(kind)==="image" ? "—" : "♫"),
            title,make("span","ts-number",enabled(entry) ? (mediaType(kind)==="image" ? "→ 图 "+number : "已启用") : entry ? "已停用" : ""),
            select, button(name ? "更换" : "上传",()=>choose(kind,i)), del);
        return line;
    }
    function draw() {
        const s=state(), ids=picked(s.row);
        dialog.querySelector("h2").textContent="第 "+String(s.index+1).padStart(2,"0")+" 段 · 参考选通器";
        dialog.querySelector(".ts-count").textContent="已启用 "+ids.length+" / 9 张图";
        const rows=dialog.querySelector(".ts-rows");
        rows.replaceChildren();
        if (s.data.control_mode==="keyframes") {
            const on=ends.filter(k=>enabled(s.row[k]));
            dialog.querySelector("h2").textContent="第 "+(s.index+1)+" 段 · 首尾帧";
            dialog.querySelector(".ts-count").textContent="已启用 "+on.length+" / 2";
            for (const k of ends) rows.append(slotRow(s,k,0,on.indexOf(k)+1));
            return;
        }
        for (let i=0;i<9;i++) rows.append(slotRow(s,"image",i,ids.indexOf(i+1)+1));
        if (s.index===0 || independent(s.data)) rows.append(slotRow(s,"video",0));
        else rows.append(make("div","ts-note","视频参考仅限第 1 段。"));
        if (independent(s.data)) rows.append(slotRow(s,"audio",0),make("div","ts-note","视频只取画面。参考音频独立选择，两者可同时启用。"));
        else rows.append(make("div","ts-note","全片共用 · 本段的全选和全不选不会改变音频"),slotRow(s,"audio",0));
    }
    function close() {
        if (!dialog) return;
        const old=dialog;
        dialog=null;
        if (old.contains(upload)) get("assets").append(upload);
        old.close();
        old.remove();
    }
    function open() {
        if (dialog) return;
        dialog = make("dialog","tela-selector");
        dialog.setAttribute("aria-label","分段参考选通器");
        const top = make("div","ts-bar"), bar = make("div","ts-bar");
        top.append(make("h2",""),make("span","ts-count"),button("完成",close));
        const keyed=state().data.control_mode==="keyframes";
        if (!keyed) bar.append(button("批量添加图片",()=>choose("image")));
        bar.append(button("全选",()=>selectAll(true)),
            button("全不选",()=>selectAll(false)),button("刷新素材库",refresh));
        const tip=keyed ? "可单独选首帧或尾帧，也可同时选择。按启用顺序使用 <Picture 1>、<Picture 2>，图片提供引导，重叠区与相邻段共享。" :
            "提示词使用左侧固定槽号，如 <Picture 3>。右侧显示送给 Tela 的编号。取消勾选会保留文件。";
        dialog.append(top,make("p","ts-tip",tip),
            bar,make("div","ts-error"),make("div","ts-rows"));
        dialog.oncancel=e=>{e.preventDefault();close();};
        for (const event of ["pointerdown","keydown","wheel","dblclick"]) dialog.addEventListener(event,e=>e.stopPropagation());
        dialog.ondragover=e=>{e.preventDefault();e.stopPropagation();};
        dialog.ondrop=e=>{e.preventDefault();e.stopPropagation();addFiles(state(),keyed ? get("kind").value : "image",[...e.dataTransfer.files]);};
        document.body.append(dialog);
        draw();
        dialog.showModal();
    }
    function show() {
        const s = state(), {data:d,row,index} = s;
        say("");
        strip.replaceChildren();
        if (d.media_mode !== "files") {close();return;}
        if (!choices) { choices={}; refresh(); }
        const kind=get("kind");
        const keyed=d.control_mode==="keyframes";
        if (keyed !== ends.includes(kind.value)) {
            kind.replaceChildren(...(keyed ? ends : ["image","video","audio"]).map(k=>new Option(labels[k],k)));
            options(picker,kind.value);
            close();
        }
        if (!keyed) {
            const vid=kind.querySelector('[value="video"]'), aud=kind.querySelector('[value="audio"]');
            vid.disabled=!independent(d) && (index!==0 || enabled(d.audio));
            aud.disabled=!independent(d) && enabled(d.scenes[0].video);
            vid.textContent=label(d,"video")+" · 静音";
            aud.textContent=label(d,"audio");
        }
        if (kind.selectedOptions[0]?.disabled) {kind.value="image";options(picker,"image");}
        const chip = (type,i,entry) => {
            if (!entry) return;
            const name = filePath(entry);
            const item = make("div","tl-chip"+(enabled(entry) ? "" : " ts-off"));
            item.title = name;
            item.append(checkbox(s,type,i,entry));
            if (mediaType(type)==="image") item.append(thumb(name));
            const del = button("×",()=>update(s,type,i,null));
            del.title = "移除 "+name;
            item.append(make("span","",type==="image" ? "图 "+(i+1) : label(d,type)+" · "+name.split("/").pop()),del);
            strip.append(item);
        };
        if (keyed) {
            for (const k of ends) chip(k,0,row[k]);
        } else {
            row.images.forEach((entry,i)=>chip("image",i,entry));
            if (index===0 || independent(d)) chip("video",0,row.video);
            chip("audio",0,independent(d) ? row.audio : d.audio);
        }
        if (!strip.children.length) strip.textContent=keyed ? "本段无帧图，按文字生成。可在首段选首帧、末段选尾帧。" :
            "本段暂无素材，点「管理参考」逐槽选择，或直接添加文件。";
        if (dialog) draw();
    }
    get("manage").onclick = open;
    get("kind").onchange = () => options(picker,get("kind").value);
    get("refresh").onclick = refresh;
    picker.onchange = () => {
        const s=state(), kind=get("kind").value, name=picker.value;
        picker.value="";
        if (name) update(s,kind,vacant(s.row)[0] ?? -1,name);
    };
    get("browse").onclick = () => choose(get("kind").value);
    return {show, close, selectAll};
}
