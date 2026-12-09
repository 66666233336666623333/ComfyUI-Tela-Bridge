import { api } from "../../scripts/api.js";

// Provider settings and credentials stay in memory. Only the instruction text persists.
let remote = {url:"", model:"", key:""};
let local = {clip:"", type:"stable_diffusion", device:"default"};
const instructionKey = "TelaBridge.enhance.instructions.v1";
const defaultInstructions = "你是 MiniMax H3 视频分镜编辑。只返回改写后的本段提示词，沿用原文语言和对白，不要解释、标题、Markdown 或 ||。" +
    "保持角色、场景、动作顺序与结局。用有限的新增时长安排自然动作，简明补充机位、光线和环境声。公共设定已自动加入，不要复述。" +
    "直接写成一个自然段。不得添加标题、标签、前缀或镜头编号。本段原文已有的尖括号素材标记必须逐一原样保留，不增删、改号或重复。不得复制公共设定的标记。";

let instructions = defaultInstructions;
try {
    instructions = localStorage.getItem(instructionKey)?.trim() || defaultInstructions;
} catch { /* Storage may be blocked in a private browsing context. */ }

function checkDraft(original, draft, common) {
    if (typeof draft !== "string" || !draft.trim()) throw Error("未得到正文，请检查模型与生成长度");
    if (draft.includes("||") || draft.includes("\0") || /<\/?think>/i.test(draft) ||
        new TextEncoder().encode(common+"\n\n"+draft).length > 65536)
        throw Error("草稿过长、含分段符或思考内容，请检查返回文本");
    const tags = s => JSON.stringify((s.match(/<(?:picture|video|audio|subject)\s*\d+>/gi) || []).sort());
    if (tags(original) !== tags(draft)) throw Error("参考标记发生变化，已保留原提示词，请重试");
    return draft.trim();
}

function endpoint(value) {
    let u;
    try { u = new URL(value.trim()); } catch { throw Error("请填写完整 API 地址"); }
    if (u.username || u.password || u.search || u.hash ||
        (u.protocol !== "https:" && !(u.protocol === "http:" && ["localhost","127.0.0.1","[::1]"].includes(u.hostname))))
        throw Error("请使用 HTTPS 地址，不要在地址中包含密钥或参数。回环地址可用 HTTP。");
    u.pathname = u.pathname.replace(/\/+$/, "");
    if (u.pathname === "/") u.pathname = "/v1";
    if (!u.pathname.endsWith("/chat/completions")) u.pathname += "/chat/completions";
    return u;
}

async function complete(text, signal) {
    const headers = {"Content-Type":"application/json"};
    if (remote.key) headers.Authorization = "Bearer " + remote.key;
    const response = await fetch(endpoint(remote.url), {
        method:"POST", signal, headers, redirect:"error", credentials:"omit", referrerPolicy:"no-referrer",
        body: JSON.stringify({model:remote.model, stream:false,
            messages:[{role:"system", content:instructions}, {role:"user", content:text}]})
    }).catch(() => { throw Error("无法连接 API，请检查地址、网络与浏览器跨域权限（CORS）"); });
    if (!response.ok) throw Error("外部 API 返回 HTTP " + response.status + "，请检查设置和额度");
    const result = await response.json().catch(()=>{throw Error("API 未返回 Chat Completions JSON");});
    const choice = result.choices?.[0];
    if (choice?.finish_reason === "length") throw Error("API 输出被截断，未采用");
    return choice?.message?.content;
}

async function generate(text, signal) {
    // Let ComfyUI's normal queue arbitrate GPU access. Do not run an LLM in an HTTP handler.
    const prompt = {
        "1": {class_type:"CLIPLoader", inputs:{clip_name:local.clip, type:local.type, device:local.device}},
        "2": {class_type:"TextGenerateV2", inputs:{clip:["1",0], prompt:instructions+"\n\n"+text,
            max_length:512, sampling_mode:"off", thinking:false, use_default_template:true}},
        "3": {class_type:"TelaBridgePromptOutput", inputs:{clip:["1",0], text:["2",0]}}
    };
    const response = await api.fetchApi("/prompt", {method:"POST", signal,
        headers:{"Content-Type":"application/json"}, body:JSON.stringify({prompt})});
    if (!response.ok) throw Error("本地任务未入队，请检查 CLIPLoader 和 TextGenerateV2 设置");
    const id = (await response.json()).prompt_id;
    if (!id) throw Error("本地任务未返回编号");
    while (!signal.aborted) {
        const res = await api.fetchApi("/history/" + encodeURIComponent(id), {signal});
        if (!res.ok) throw Error("暂时无法读取本地任务记录");
        const job = (await res.json())[id];
        if (job) {
            if (job.status?.status_str !== "success")
                throw Error("本地模型生成失败，请检查模型是否支持文本生成、可用显存与 ComfyUI 任务记录");
            return job.outputs?.["3"]?.text?.[0];
        }
        await new Promise(resolve => setTimeout(resolve, 900));
    }
}

function popup(title, html) {
    const dialog = document.createElement("dialog");
    dialog.className = "tela-selector tela-enhance";
    dialog.innerHTML = '<h2></h2>' + html +
        '<div class="ts-error" role="status"></div><div class="ts-bar"><button name="save">保存设置</button><button name="cancel">取消</button></div>';
    dialog.querySelector("h2").textContent = title;
    const field = name => dialog.querySelector('[name="'+name+'"]');
    const error = message => { dialog.querySelector(".ts-error").textContent = message; };
    field("cancel").onclick = () => dialog.close();
    dialog.onclose = () => dialog.remove();
    dialog.addEventListener("keydown", e => e.stopPropagation());
    document.body.append(dialog);
    dialog.showModal();
    return {dialog, field, error};
}

function settingsPopup(title, html = "") {
    const editor = '<label>LLM 改写指令<textarea name="instructions" rows="8" spellcheck="false"></textarea></label>' +
        '<div class="te-actions"><button type="button" name="resetInstructions">恢复默认</button>' +
        '<span>本地 LLM 与外部 API 共用，保存在此浏览器。</span></div>' +
        '<p class="ts-tip">写明改写风格、语言和输出格式。公共设定、本段原文和时长会自动附上，参考标记仍须原样保留。</p>';
    const section = "提示词增强设置";
    const view = popup(title || section, html + (title ?
        '<details><summary>' + section + '</summary>' + editor + '</details>' : editor));
    const {dialog,field,error} = view;
    const input = field("instructions");
    input.value = instructions;
    field("resetInstructions").onclick = () => {
        input.value = defaultInstructions;
        input.focus();
        error("");
    };
    field("save").onclick = () => {
        const value = input.value.trim();
        if (!value) {
            const details = input.closest("details");
            if (details) details.open = true;
            input.focus();
            return error("LLM 改写指令不能为空，可点“恢复默认”");
        }
        try { view.saveProvider?.(); } catch (e) { return error(e.message); }
        let notice = "";
        if (instructions !== value) {
            instructions = value;
            try {
                if (value === defaultInstructions) localStorage.removeItem(instructionKey);
                else localStorage.setItem(instructionKey, value);
            } catch { notice = "浏览器无法保存改写指令，本次设置仅在当前页面有效。"; }
        }
        dialog.close(notice);
    };
    return view;
}

function settings(mode) {
    if (mode === "off") return settingsPopup().dialog;
    if (mode === "api") {
        const view = settingsPopup("外部 API · Chat Completions",
            '<label>服务地址<input name="url" type="url" placeholder="https://example.com/v1" autocomplete="off"></label>'+
            '<label>模型 ID<input name="model" placeholder="服务商提供的模型名" autocomplete="off"></label>'+
            '<label>API Key<input type="password" name="key" autocomplete="new-password" placeholder="可留空"></label>'+
            '<p class="ts-tip">点击“增强本段”才发送改写指令、公共设定、本段文字和时长。浏览器直连，服务须允许跨域。密钥仅在当前页面内存中，刷新即清除。</p>');
        const {dialog,field} = view;
        for (const k of ["url","model","key"]) field(k).value = remote[k];
        view.saveProvider = () => {
            const url = endpoint(field("url").value).href;
            const model = field("model").value.trim();
            if (!model) throw Error("请填写模型 ID");
            remote = {url, model, key:field("key").value.trim()};
        };
        return dialog;
    }
    const view = settingsPopup("本地 LLM · ComfyUI TextGenerateV2",
        '<label>文本生成模型<select name="clip"></select></label><label>CLIPLoader 类型<select name="type"></select></label>'+
        '<label>运行设备<select name="device"><option value="default">自动 · 优先使用 GPU</option><option value="cpu">CPU</option></select></label>'+
        '<p class="ts-tip">选择支持文本生成的模型。列表来自 text_encoders，普通 CLIP 不支持生成。增强单独进入 ComfyUI 队列，文字会出现在本地任务记录里。完成后卸载本次文本模型以便 Tela 使用显存。</p>');
    const {dialog,field,error} = view;
    field("save").disabled = true;
    field("device").value = local.device;
    api.fetchApi("/object_info/CLIPLoader").then(r => r.json()).then(result => {
        const required = result.CLIPLoader.input.required;
        const names = required.clip_name[0];
        if (!names.length) throw Error();
        field("clip").replaceChildren(...names.map(s => new Option(s,s)));
        field("type").replaceChildren(...required.type[0].map(s => new Option(s,s)));
        field("clip").value = names.includes(local.clip) ? local.clip :
            names.find(s => /qwen3[._]5.*9b.*bf16/i.test(s)) || names.find(s => /qwen|gemma|llama/i.test(s)) || names[0];
        field("type").value = local.type;
        field("save").disabled = false;
    }).catch(()=>error("未找到可用的文本编码器，请检查本地模型目录"));
    view.saveProvider = () => {
        local = {clip:field("clip").value, type:field("type").value, device:field("device").value};
    };
    return dialog;
}

export function enhanceEditor(get, read, apply) {
    const mode = get("enhancer"), gear = get("settings"), run = get("enhance"), status = get("enhanceStatus");
    let controller, dialog;
    function update() {
        mode.disabled = Boolean(controller);
        run.disabled = mode.value === "off";
        gear.disabled = Boolean(controller);
        run.textContent = controller ? "停止等待" : "增强本段";
        run.title = mode.value === "api" && remote.url ? "发送给 " + new URL(remote.url).host : "";
    }
    mode.onchange = () => { status.textContent = ""; update(); };
    gear.onclick = () => {
        dialog = settings(mode.value);
        dialog.addEventListener("close", e=>{ status.textContent = e.target.returnValue; update(); });
    };
    run.onclick = async () => {
        if (controller) return controller.abort();
        const external = mode.value === "api";
        if (external ? !remote.model : !local.clip) return gear.click();
        const request = controller = new AbortController();
        const timer = setTimeout(() => request.abort("timeout"), external ? 90000 : 600000);
        update();
        try {
            const context = read();
            const {index, revision, prompt, common, range} = context;
            if (!prompt.trim()) throw Error("请先填写本段提示词");
            if (!range) throw Error("请先确认时间轴档位有效");
            const rule = /<(?:picture|video|audio|subject)\s*\d+>/i.test(prompt) ?
                "仅保留本段原文的素材标记。" : "本段无素材标记，请只输出纯文本，禁止出现尖括号。";
            const text = rule + "\n本段时长 " + ((range.end-range.start)/24).toFixed(3) + " 秒，新增 " +
                (range.new/24).toFixed(3) + " 秒。\n公共设定（仅参考）\n" + common + "\n本段提示词\n" + prompt;
            const stale = () => {
                const now = read();
                if (now.revision !== revision || now.index !== index) throw Error("时间轴已改变，请在目标段重新增强");
            };
            status.textContent = external ? "正在请求 " + new URL(remote.url).host : "本地模型排队或生成中…";
            const answer = await (external ? complete : generate)(text, request.signal);
            request.signal.throwIfAborted();
            stale();
            const draft = checkDraft(prompt, answer, common);
            const view = popup("第 " + (index+1) + " 段 · 增强预览",
                '<label>原提示词<textarea readonly name="original" rows="3"></textarea></label>' +
                '<label>增强草稿 · 可编辑<textarea name="draft" rows="8"></textarea></label>');
            dialog = view.dialog;
            view.field("original").value = prompt;
            view.field("draft").value = draft;
            const button = view.field("save");
            button.name = "apply";
            button.textContent = "采用本段";
            button.onclick = () => {
                try {
                    stale();
                    apply(checkDraft(prompt, view.field("draft").value, common));
                    view.dialog.close();
                } catch (e) { view.error(e.message); }
            };
            status.textContent = "";
        } catch (e) {
            status.textContent = request.signal.aborted ? (request.signal.reason === "timeout" ? "增强超时" : "已停止等待") +
                (external ? "" : "，本地已提交的任务仍可在队列中查看") : e.message;
        } finally {
            clearTimeout(timer);
            controller = null;
            update();
        }
    };
    update();
    return () => { controller?.abort(); dialog?.close(); };
}
