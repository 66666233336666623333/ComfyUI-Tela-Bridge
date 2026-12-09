// Run with Playwright and a local ComfyUI, using an isolated browser context. Never queues a render.
const {chromium} = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");

async function main() {
    const url = process.argv[2] || "http://127.0.0.1:8188";
    const graph = JSON.parse(fs.readFileSync(path.resolve(__dirname,"../workflows/Tela-H3.json")));
    const browser = await chromium.launch({
        executablePath: process.env.TELA_TEST_BROWSER || (process.platform === "win32" ?
            "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" : undefined),
        headless: true, args:["--disable-gpu","--disable-background-networking","--no-first-run","--no-proxy-server"]
    });
    const page = await browser.newPage({viewport:{width:1520,height:1060}});
    const shot = process.argv[3];
    const errors = [];
    try {
        await page.route("**/*", route => {
            const u = new URL(route.request().url());
            if (u.origin !== new URL(url).origin && ["https:", "http:"].includes(u.protocol)) return route.abort();
            if (route.request().method() !== "GET" && !u.pathname.endsWith("/tela_bridge/timeline/preview"))
                return route.fulfill({json:{}});
            return route.continue();
        });
        page.on("pageerror", e => {if (/timeline\.js|segment_tools\.js|prompt_enhance\.js/.test(e.stack)) errors.push(e.message);});
        page.setDefaultTimeout(15000);
        await page.goto(url,{waitUntil:"domcontentloaded",timeout:45000});
        await page.waitForFunction(() => window.app?.graph && window.LiteGraph?.registered_node_types?.TelaBridgeTimeline, null, {timeout:55000});
        const load = async g => {
            await page.evaluate(async graph => {
                await window.app.loadGraphData(graph);
                const ds = window.app.canvas.ds;
                ds.scale = 0.8;
                ds.offset = [-275, 36];
                window.app.canvas.setDirty(true,true);
            }, g);
            await page.locator(".tela-timeline [data-k=count]").waitFor({state:"visible"});
        };
        await load(graph);
        const field = key => page.locator('.tela-timeline [data-k="' + key + '"]');
        const waitText = async (key, text) => page.waitForFunction(([k,t]) =>
            document.querySelector('.tela-timeline [data-k="'+k+'"]')?.textContent.includes(t), [key,text]);
        const change = async (k,x) => {await field(k).fill(String(x)); await field(k).press("Tab");};
        const read = () => page.evaluate(async () => {
            const p = await window.app.graphToPrompt();
            return JSON.parse(p.output["19"].inputs.timeline_data);
        });
        await waitText("duration", "8.000");
        assert.deepEqual(await read(),JSON.parse(graph.nodes.find(n=>n.id===19).widgets_values[0]));
        await waitText("family","Ref2VA");
        if (process.env.TELA_D2C_BROWSER) {
            await field("control").selectOption("independent");
            await waitText("summary","音视频前缀锁定");
            for (const n of [1,2]) {
                if (n===2) await field("next").click();
                await field("manage").click();
                const dialog=page.locator("dialog.tela-selector");
                await dialog.locator('[data-slot="video_1"] select').selectOption("TelaBridge/D2C/part"+n+".mkv");
                await dialog.locator('[data-slot="audio_1"] select').selectOption("TelaBridge/D2C/part"+n+".wav");
                await dialog.locator('[data-slot="audio_1"] input').click();
                await dialog.locator('[data-slot="audio_1"] input').click();
                if (n===2 && shot) await page.screenshot({path:shot});
                await dialog.getByText("完成",{exact:true}).click();
            }
            const d=await read();
            assert.equal(d.continuation,"independent");
            for (const [i,row] of d.scenes.slice(0,2).entries()) {
                assert.equal(row.video.path || row.video,"TelaBridge/D2C/part"+(i+1)+".mkv");
                assert.equal(row.audio.path,"TelaBridge/D2C/part"+(i+1)+".wav");
                assert.equal(row.audio.enabled,true);
            }
            const snap=await page.evaluate(()=>window.app.graph.serialize());
            await load(snap);
            await waitText("summary","音视频前缀锁定");
            assert.deepEqual(await read(),d);
            assert.deepEqual(errors,[]);
            await field("control").selectOption("references");
            await waitText("notice","逐段素材");
            assert.deepEqual(await read(),d);
            await field("control").selectOption("keyframes");
            await field("control").selectOption("independent");
            assert.deepEqual(await read(),d);
            console.log("PASS D2-C per-scene audio and video, enable, persist, restore and mode guard");
            if (process.env.TELA_VERIFY_GRAPH) {
                const readFile = f => JSON.parse(fs.readFileSync(path.join(process.env.TELA_VERIFY_GRAPH,f),"utf8"));
                await load(readFile("D2C-test.json"));
                await waitText("summary","音视频前缀锁定");
                const native = await page.evaluate(async()=> (await window.app.graphToPrompt()).output);
                for (const [id,n] of Object.entries(readFile("test.api.json"))) {
                    assert.equal(native[id].class_type,n.class_type);
                    for (const [k,v] of Object.entries(n.inputs))
                        assert.deepEqual(native[id].inputs[k],v,id+"."+k);
                }
                assert.deepEqual(errors,[]);
                console.log("PASS exported UI graph matches every submitted API input");
            }
            return;
        }
        const guide=await field("guide").getAttribute("href");
        assert.equal(new URL(guide).origin,new URL(url).origin);
        const response=await page.request.get(guide);
        assert.ok(response.ok() && (await response.text()).includes("H3 分段视频工作流"));
        const native = await page.evaluate(async()=> (await window.app.graphToPrompt()).output);
        const fixture=JSON.parse(fs.readFileSync(path.resolve(__dirname,"../tools/Tela-H3.api.json")));
        for (const [id,n] of Object.entries(fixture)) {
            assert.equal(native[id].class_type,n.class_type);
            for (const [k,v] of Object.entries(n.inputs)) assert.deepEqual(native[id].inputs[k],v,id+"."+k);
        }
        assert.equal(await field("segment_frames").locator("option").count(),15);
        assert.equal(await field("overlap_frames").locator("option").count(),5);
        assert.ok(await field("scene_overlap").isDisabled());
        if (shot) await page.screenshot({path:shot});
        const measure = async label => {
            const box = await page.evaluate(async () => {
                await new Promise(r => requestAnimationFrame(()=>requestAnimationFrame(r)));
                const node = app.graph.getNodeById(19);
                const root = document.querySelector(".tela-timeline");
                const parents = [];
                for (let el = root; el && parents.length < 4; el = el.parentElement) {
                    parents.push([el.className,el.getBoundingClientRect().width,el.getAttribute("style")?.slice(0,250)]);
                }
                return {expected:node.size[0] * app.canvas.ds.scale, width:root.getBoundingClientRect().width, parents};
            });
            console.log(label,Math.round(box.width),Math.round(box.expected));
            assert.ok(Math.abs(box.width-box.expected)<32, label+" editor width collapsed");
        };
        await page.evaluate(()=>{app.canvas.ds.scale=.72;app.canvas.setDirty(true,true);});
        await measure("initial");
        await field("next").click();
        await measure("next");
        await field("prev").click();
        await measure("prev");
        await field("strip").locator("input").first().click();
        await measure("picture");
        await field("strip").locator("input").first().click();
        await field("plus").click();
        await measure("plus");
        await field("minus").click();
        await measure("minus");
        await field("prev").click();
        for (const [w,scale] of [[840,.82],[710,.92]]) {
            await page.evaluate(([width,zoom])=>{
                const node=app.graph.getNodeById(19);
                node.setSize([width, node.size[1]]);
                app.canvas.ds.scale=zoom;
                app.canvas.setDirty(true,true);
            }, [w,scale]);
            await field("next").click();
            await measure("resize");
            await field("prev").click();
        }
        await change("count", 7);
        await field("segment_frames").selectOption("141");
        await field("overlap_frames").selectOption("56");
        await waitText("duration","27.125");
        await field("tabs").locator("button").last().click();
        await field("prompt").fill("第七段 · 保存重开");
        await field("library").selectOption("TelaBridge/cara-face.png");
        await field("common").fill("公共场景");
        await field("duplicate").click();
        assert.equal((await read()).count,8);
        await field("prompt").fill("副本");
        await field("left").click();
        assert.equal((await read()).scenes[6].prompt,"副本");
        await field("right").click();
        await field("clear").click();
        await field("inherit").click();
        assert.deepEqual((await read()).scenes[7].images,(await read()).scenes[6].images);
        await field("minus").click();
        await change("count", 2);
        const saved = await page.evaluate(()=>window.app.graph.serialize());
        await load(saved);
        await waitText("duration","9.417");
        assert.equal(await field("count").inputValue(),"2");
        await change("count", 7);
        await waitText("duration","27.125");
        await field("tabs").locator("button").last().click();
        assert.equal(await field("prompt").inputValue(),"第七段 · 保存重开");
        const edit = await read();
        assert.equal(edit.common_prompt,"公共场景");
        assert.equal(edit.scenes[6].images[0].path || edit.scenes[6].images[0],'TelaBridge/cara-face.png');
        assert.equal(edit.count,7);
        assert.equal(edit.scenes.length,7);
        await field("tabs").locator("button").nth(3).click();
        await field("minus").click();
        const middle = await read();
        assert.equal(middle.count,6);
        assert.deepEqual(middle.scenes,edit.scenes.filter((_,i)=>i!==3));
        await field("undoDelete").click();
        assert.deepEqual(await read(),edit);
        await field("tabs").locator("button").first().click();
        await field("minus").click();
        assert.deepEqual((await read()).scenes,edit.scenes.slice(1));
        await field("undoDelete").click();
        await change("count",33);
        await waitText("duration","119.208");
        await change("count",34);
        await waitText("warning","最多可排 33 段");
        await change("count",169);
        assert.equal(await field("count").inputValue(),"34");
        await change("count",1);
        assert.ok(await field("minus").isDisabled());
        assert.ok(await field("overlap_frames").isDisabled());
        await field("segment_frames").selectOption("345");
        await waitText("duration","14.375");
        assert.equal(await field("overlap_frames").locator("option").count(),19);
        await change("count",2);
        await field("overlap_frames").selectOption("328");
        await field("segment_frames").selectOption("107");
        await waitText("notice","已降至");
        assert.equal((await read()).overlap_frames,90);
        if (process.argv[4]) {
            const savedGraph = JSON.parse(fs.readFileSync(process.argv[4]));
            const expected = JSON.parse(savedGraph.nodes.find(n=>n.type==="TelaBridgeTimeline").widgets_values[0]);
            await load(savedGraph);
            await waitText("duration", " 秒");
            const actual = await read();
            // Do not log private scene text in diagnostics.
            assert.ok(JSON.stringify(actual) === JSON.stringify(expected), "Saved timeline changed during import");
            assert.equal(await field("tabs").locator("button").count(), expected.count);
            console.log("PASS imported scene count", expected.count, await field("duration").textContent());
        }
        const integrated=graph;
        const fl=structuredClone(graph);
        const node=id=>fl.nodes.find(n=>n.id===id);
        node(2).widgets_values[1]="minimax-h3-fl2va-nvfp4.safetensors";
        node(3).widgets_values[1]="minimax_h3_fl2v_turbo_4step_v1.3_768p_comfyui_bf16.safetensors";
        node(4).widgets_values[3]=4;
        const timeline=JSON.parse(node(19).widgets_values[0]);
        Object.assign(timeline,{overlap_frames:39,control_mode:"keyframes"});
        node(19).widgets_values[0]=JSON.stringify(timeline);
        await load(fl);
        const imported = await read();
        console.log("FL2VA import",imported.segment_frames,imported.overlap_frames,imported.scenes[0].prompt.length);
        assert.deepEqual(await page.evaluate(async()=>{const p=await app.graphToPrompt();return [p.output["4"].inputs.steps,p.output["4"].inputs.cfg]}),[4,1]);
        await waitText("duration","7.292");
        await waitText("family","FL2VA");
        assert.ok(await field("control").isDisabled());
        assert.equal(await field("kind").locator("option").count(),2);
        assert.equal(await field("control").inputValue(),"keyframes");
        await field("next").click();
        await field("manage").click();
        const framePicker=page.locator("dialog.tela-selector");
        assert.equal(await framePicker.locator(".ts-slot").count(),2);
        assert.equal(await framePicker.locator('[data-slot="image_1"]').count(),0);
        await framePicker.locator('[data-slot="last_frame_1"] input').click();
        assert.equal((await read()).scenes[1].last_frame.enabled,false);
        await framePicker.locator('[data-slot="last_frame_1"] input').click();
        await framePicker.getByText("完成",{exact:true}).click();
        if(shot) await page.screenshot({path:shot.replace(".png","-fl2va.png")});
        const switchModel = async name=>page.evaluate(model=>{
            const n=app.graph.getNodeById(2);
            n.widgets.find(w=>w.name==="model").value=model;
            app.canvas.setDirty(true,true);
        },name);
        await switchModel(integrated.nodes.find(n=>n.id===2).widgets_values[1]);
        await waitText("family","Ref2VA");
        const preset = async()=>page.evaluate(async()=>{
            const g=(await window.app.graphToPrompt()).output;
            return [g["3"].inputs.name_1,g["4"].inputs.steps];
        });
        assert.deepEqual(await preset(),[fixture["3"].inputs.name_1,8]);
        assert.equal(await field("control").inputValue(),"references");
        await field("control").selectOption("keyframes");
        assert.ok((await read()).scenes[1].last_frame.enabled);
        await field("control").selectOption("references");
        await switchModel(fl.nodes.find(n=>n.id===2).widgets_values[1]);
        await waitText("family","FL2VA");
        assert.equal((await read()).control_mode,"keyframes");
        assert.ok(await field("control").isDisabled());
        assert.deepEqual(await preset(),[node(3).widgets_values[1],4]);
        console.log("PASS model switching, keyframe gates, first/middle/last deletion and undo");
        await load(integrated);
        await waitText("duration","8.000");
        await measure("integrated");
        // Mock both providers at the HTTP boundary. No external call and no real queue item.
        let external = 0, local = 0, answer = "灯光缓缓亮起，<Picture 1> 抬头。";
        const provider = "https://llm.example.invalid/v1/chat/completions";
        const custom = "用短句描述动作，保留对白。\n只写可见的画面。";
        await page.route(provider, async route => {
            const req = route.request();
            if (req.method()==="OPTIONS") return route.fulfill({status:204,headers:{
                "Access-Control-Allow-Origin":"*", "Access-Control-Allow-Headers":"Authorization, Content-Type",
                "Access-Control-Allow-Methods":"POST"}});
            const body=req.postDataJSON();
            assert.equal(body.model,"mock-chat");
            assert.deepEqual(body.messages[0],{role:"system",content:custom});
            assert.equal(req.headers().authorization,"Bearer test-secret");
            assert.ok(body.messages[1].content.includes("抬头"));
            assert.ok(!JSON.stringify(body).includes(".png"));
            external++;
            await route.fulfill({headers:{"Access-Control-Allow-Origin":"*"},json:{choices:[{message:{content:answer}}]}});
        });
        await page.route(/\/prompt$/, async route => {
            if (route.request().method()!=="POST") return route.fallback();
            const p=route.request().postDataJSON().prompt;
            assert.equal(p["1"].class_type,"CLIPLoader");
            assert.equal(p["2"].class_type,"TextGenerateV2");
            assert.ok(p["2"].inputs.prompt.startsWith(custom+"\n\n"));
            assert.equal(p["3"].class_type,"TelaBridgePromptOutput");
            assert.ok(!JSON.stringify(p).includes("test-secret"));
            local++;
            await route.fulfill({json:{prompt_id:"tela-local-test"}});
        });
        await page.route("**/history/tela-local-test", r => r.fulfill({json:{
            "tela-local-test":{status:{status_str:"success"}, outputs:{"3":{text:["<Picture 1> 望向天空。"]}}}
        }}));
        const modal = page.locator("dialog.tela-enhance");
        const opt = key => modal.locator('[name="'+key+'"]');
        await field("prompt").fill("<Picture 1> 抬头");
        assert.equal(await field("enhancer").inputValue(),"off");
        await field("settings").click();
        const original = await opt("instructions").inputValue();
        assert.ok(original.includes("MiniMax H3"));
        if (shot) await page.screenshot({path:shot.replace(".png","-instructions.png")});
        await opt("instructions").fill("   ");
        await opt("save").click();
        assert.match(await modal.locator(".ts-error").textContent(),/不能为空/);
        await opt("instructions").fill(custom);
        await opt("save").click();
        await page.reload({waitUntil:"domcontentloaded"});
        await page.waitForFunction(() => window.app?.graph && window.LiteGraph?.registered_node_types?.TelaBridgeTimeline);
        await load(integrated);
        await waitText("duration","8.000");
        await field("prompt").fill("<Picture 1> 抬头");
        await field("enhancer").selectOption("api");
        await field("settings").click();
        await modal.getByText("提示词增强设置",{exact:true}).click();
        assert.equal(await opt("instructions").inputValue(),custom);
        await opt("resetInstructions").click();
        assert.equal(await opt("instructions").inputValue(),original);
        await opt("cancel").click();
        await field("settings").click();
        await modal.getByText("提示词增强设置",{exact:true}).click();
        assert.equal(await opt("instructions").inputValue(),custom);
        await opt("url").fill("https://llm.example.invalid/v1");
        await opt("model").fill("mock-chat");
        await opt("key").fill("test-secret");
        await opt("save").click();
        assert.equal(external,0);
        await field("enhance").click();
        await opt("draft").waitFor();
        assert.equal(await opt("draft").inputValue(),answer);
        assert.equal((await read()).scenes[0].prompt,"<Picture 1> 抬头");
        await opt("apply").click();
        assert.equal((await read()).scenes[0].prompt,answer);
        answer="错误引用 <Picture 2>";
        await field("enhance").click();
        await waitText("enhanceStatus","参考标记");
        assert.equal(external,2);
        assert.ok(!JSON.stringify(await page.evaluate(()=>app.graph.serialize())).includes("test-secret"));
        await field("enhancer").selectOption("local");
        await field("settings").click();
        await modal.getByText("提示词增强设置",{exact:true}).click();
        assert.equal(await opt("instructions").inputValue(),custom);
        assert.ok(!JSON.stringify(await page.evaluate(()=>app.graph.serialize())).includes("用短句描述动作"));
        assert.ok(!await page.evaluate(()=>Object.values(localStorage).some(v=>v.includes("test-secret"))));
        await opt("clip").locator("option").first().waitFor({state:"attached"});
        await opt("save").click();
        await field("enhance").click();
        await opt("draft").waitFor();
        await opt("cancel").click();
        assert.equal(local,1);
        await field("settings").click();
        await modal.getByText("提示词增强设置",{exact:true}).click();
        await opt("resetInstructions").click();
        await opt("save").click();
        await field("enhancer").selectOption("off");
        await field("settings").click();
        assert.equal(await opt("instructions").inputValue(),original);
        await opt("cancel").click();
        console.log("PASS shared LLM instructions, persistence, cancel, empty validation and reset");
        assert.equal((await read()).scenes[0].prompt,"灯光缓缓亮起，<Picture 1> 抬头。");
        console.log("PASS prompt settings, local queue, API body, apply/cancel, invalid tags, no credential in graph");
        await load(integrated);
        await waitText("duration","8.000");
        const manager=page.locator("dialog.tela-selector");
        const slot=(i)=>manager.locator('[data-slot="image_'+i+'"]');
        const check=(i)=>slot(i).locator("input");
        await field("manage").click();
        await manager.waitFor({state:"visible"});
        assert.equal(await manager.locator('[data-slot^="image_"]').count(),9);
        assert.equal(await manager.locator('[data-slot="video_1"]').count(),1);
        assert.ok(await check(2).isChecked());
        await check(2).click();
        assert.ok(!await check(2).isChecked());
        assert.ok((await read()).scenes[0].images[1].path.endsWith("dama_sheet_final.png"));
        await manager.getByText("完成",{exact:true}).click();
        await field("next").click();
        await field("manage").click();
        assert.equal(await manager.locator('[data-slot="video_1"]').count(),0);
        assert.ok(await check(1).isChecked());
        assert.ok(await check(2).isDisabled());
        await slot(7).locator("select").selectOption("TelaBridge/cara-face.png");
        await check(1).click();
        assert.ok(!await check(1).isChecked());
        assert.equal(await slot(7).locator(".ts-number").textContent(),"→ 图 1");
        await manager.getByText("全选",{exact:true}).click();
        assert.ok(await check(1).isChecked() && await check(7).isChecked());
        await manager.getByText("全不选",{exact:true}).click();
        assert.ok(!await check(1).isChecked() && !await check(7).isChecked());
        await check(7).click();
        if (shot) await page.screenshot({path:shot.replace(".png","-picker.png")});
        await manager.getByText("完成",{exact:true}).click();
        await field("prompt").fill("测试 <Picture 7>");
        await field("strip").locator("input").last().click();
        await waitText("validation","未勾选");
        await field("strip").locator("input").last().click();
        await field("prev").click();
        assert.ok(!await field("strip").locator("input").nth(1).isChecked());
        const selected = await read();
        const sceneGraph=await page.evaluate(()=>window.app.graph.serialize());
        await load(sceneGraph);
        await waitText("duration","8.000");
        assert.deepEqual(await read(),selected);
        await field("next").click();
        assert.ok(!await field("strip").locator("input").first().isChecked());
        assert.ok(await field("strip").locator("input").last().isChecked());
        await field("duplicate").click();
        await field("clear").click();
        assert.equal((await read()).scenes[2].images[6].enabled,false);
        assert.equal((await read()).scenes[1].images[6].enabled,true);
        await field("inherit").click();
        assert.equal((await read()).scenes[2].images[6].enabled,true);
        await field("strip").locator("input").last().click();
        assert.equal((await read()).scenes[1].images[6].enabled,true);
        await field("manage").click();
        await slot(7).locator("button").last().click();
        assert.ok(await check(7).isDisabled());
        await manager.getByText("完成",{exact:true}).click();
        await load(integrated);
        await waitText("duration","8.000");
        console.log("PASS per-scene slot gating, sparse selection, duplicate isolation, inheritance, reload");
        await field("next").click();
        await measure("next in integrated");
        await field("library").locator("option").nth(1).waitFor({state:"attached"});
        await field("library").selectOption("TelaBridge/cara-face.png");
        assert.equal((await read()).scenes[1].images.length,2);
        await field("strip").locator("button").last().click();
        assert.equal((await read()).scenes[1].images.length,1);
        await field("frames").selectOption("124");
        await waitText("duration","8.708");
        assert.equal((await read()).scenes[1].frames,124);
        await field("scene_overlap").selectOption("39");
        await waitText("duration","8.000");
        assert.equal((await read()).scenes[1].overlap_frames,39);
        assert.ok(await field("kind").locator('[value="video"]').isDisabled());
        await field("prev").click();
        await field("kind").selectOption("video");
        await field("library").selectOption("TelaBridge/guide-crush-3s.mp4");
        assert.equal((await read()).scenes[0].video,"TelaBridge/guide-crush-3s.mp4");
        assert.ok(await field("right").isDisabled());
        const agentNumber = async () => {
            await page.waitForFunction(()=>/^Agent #\d+$/.test(
                document.querySelector(".tela-timeline [data-k=agent]")?.textContent));
            return Number((await field("agent").textContent()).split("#")[1]);
        };
        const firstEditor = await agentNumber();
        assert.equal(await field("token").count(),0);
        const base = url + "/tela_bridge/timeline";
        const endpoint = base + "/live?editor=" + firstEditor;
        const liveRead = async () => {
            const res=await page.request.get(endpoint);
            assert.equal(res.status(),200);
            return res.json();
        };
        const livePatch = (revision,patch) => page.request.patch(endpoint,{data:{revision,patch}});
        const list = async () => (await (await page.request.get(base+"/editors")).json()).editors;
        const active=await list();
        assert.ok(active.includes(firstEditor));
        if (active.length===1) assert.equal((await (await page.request.get(base+"/live")).json()).editor,firstEditor);
        assert.equal((await page.request.get(endpoint,{headers:{Origin:"https://other.invalid"}})).status(),403);
        assert.equal((await page.request.get(endpoint,{headers:{"X-Forwarded-For":"192.0.2.13"}})).status(),200);
        const snap=await liveRead();
        assert.deepEqual(snap.data,await read());
        await field("prompt").fill("手动编辑");
        assert.equal((await livePatch(snap.revision,{count:1})).status(),409);
        const current=await liveRead();
        assert.equal(current.data.scenes[0].prompt,"手动编辑");
        assert.equal((await livePatch(current.revision,{scenes:{2:{video:"bad.mp4"}}})).status(),400);
        assert.equal((await livePatch(current.revision,{scenes:{2:{images:["../outside.png"]}}})).status(),400);
        const res=await livePatch(current.revision,{count:3,common_prompt:"同一场景",scenes:{
            1:{frames:141,prompt:"第一段 <Picture 1> <Video 1>",image_slots:{"2":false}},
            2:{frames:124,overlap_frames:39,prompt:"第二段",images:[]},
            3:{frames:107,prompt:"第三段 <Picture 1>",images:["TelaBridge/cara-face.png"]}
        }});
        if (!res.ok()) throw new Error("Live PATCH "+res.status()+" "+(await res.text()).slice(0,160));
        const result=await res.json();
        assert.deepEqual(result.timing.starts,[0,85,170]);
        assert.equal(result.data.scenes[0].images[1].enabled,false);
        assert.ok(!await field("strip").locator("input").nth(1).isChecked());
        await waitText("duration","12.958");
        await field("tabs").locator("button").last().click();
        assert.equal(await field("prompt").inputValue(),"第三段 <Picture 1>");
        assert.deepEqual(await read(),result.data);
        await measure("live edit");
        const roundtrip=await page.evaluate(()=>window.app.graph.serialize());
        assert.ok(!JSON.stringify(roundtrip).includes("Agent #"));
        await field("agent").click();
        await waitText("agent","已暂停");
        for (let n=0;n<30 && (await list()).includes(firstEditor);n++) await page.waitForTimeout(100);
        assert.equal((await page.request.get(endpoint)).status(),404);
        await field("agent").click();
        const resumed = await agentNumber();
        assert.notEqual(resumed,firstEditor);
        assert.equal((await page.request.patch(base+"/live?editor="+resumed,
            {data:{revision:result.revision,patch:{count:1}}})).status(),409);
        await load(roundtrip);
        await waitText("duration","12.958");
        assert.deepEqual(await read(),result.data);
        const reopened = await agentNumber();
        assert.notEqual(reopened,resumed);
        assert.equal((await page.request.get(endpoint)).status(),404);
        if (shot) await page.screenshot({path:shot});
        console.log("PASS automatic LAN GET/PATCH, pause, resume, stale browser protection, local media, independent timing, re-open");
        // Verify the shipped client against this isolated, unsaved browser tab.
        if (process.env.TELA_TEST_PYTHON) {
            const exec = require("node:util").promisify(require("node:child_process").execFile);
            const dir = path.resolve(__dirname,"../skills/tela-h3");
            const run = async (...args) => JSON.parse((await exec(process.env.TELA_TEST_PYTHON,
                ["-B","-X","utf8","scripts/timeline.py",...args,"--live","--editor",String(reopened),"--url",url],
                {cwd:dir,windowsHide:true})).stdout);
            const prior=await run("read");
            assert.equal(prior.editor,reopened);
            const compat = await exec(process.env.TELA_TEST_PYTHON,
                ["-B","-X","utf8","../../tools/timeline_agent.py","--editor",String(reopened),"--url",url],
                {cwd:dir,windowsHide:true});
            assert.deepEqual(JSON.parse(compat.stdout),prior);
            if ((await list()).length===1) {
                const direct = await exec(process.env.TELA_TEST_PYTHON,
                    ["-B","-X","utf8","scripts/timeline.py","read","--live","--url",url],
                    {cwd:dir,windowsHide:true});
                assert.deepEqual(JSON.parse(direct.stdout),prior);
                console.log("PASS automatic CLI selection without credentials or editor number");
            }
            const drama=["--patch","references/drama.json","--cues","references/drama-cues.json"];
            const planned=await run("plan",...drama);
            assert.deepEqual(planned.direction.scenes.map(s=>s.new),[[0,141],[141,226],[226,311]]);
            assert.deepEqual(planned.direction.scenes[1].windows[0].local_new,[56,141]);
            const checked=await run("check",...drama);
            assert.deepEqual(checked.timing,planned.timing);
            assert.deepEqual(checked.direction.warnings,[]);
            assert.deepEqual(checked.direction.scenes[0].pictures,{"3":1,"7":2});
            assert.equal(checked.revision,prior.revision);
            await assert.rejects(run("apply","--patch","references/frames.json","--cues",
                "references/drama-cues.json","--revision",String(prior.revision)),/超出新增区/);
            assert.deepEqual(await run("read"),prior);
            console.log("PASS drama schedule, cue boundaries, reference slots, rejected invalid live edit");
            const patch=["--patch","references/frames.json"];
            const before=await run("check",...patch);
            assert.equal(before.timing.output,192);
            assert.deepEqual(before.direction.scenes[1].anchors,{last_frame:191});
            assert.deepEqual(await read(),prior.data);
            const written=await run("apply",...patch,"--revision",String(before.revision));
            assert.ok(written.revision>prior.revision);
            assert.deepEqual(written.data,await read());
            assert.equal((await read()).control_mode,"keyframes");
            await field("agent").click();
            console.log("PASS skill read, preflight without mutation, live apply and read-back");
        }
        assert.deepEqual(errors,[]);
        console.log("PASS timeline UI: prompt serialization, editing, ordering, pictures, drafts, reload, bounds");
    } catch(e) {
        console.log(await page.evaluate(()=>({
            app:!!window.app?.graph, registered:!!window.LiteGraph?.registered_node_types?.TelaBridgeTimeline,
            root:document.querySelectorAll(".tela-timeline").length,
            summary:document.querySelector(".tela-timeline [data-k=summary]")?.textContent,
            warning:document.querySelector(".tela-timeline [data-k=warning]")?.textContent
        })), errors);
        if (shot) await page.screenshot({path:shot});
        throw e;
    } finally {await browser.close();}
}
main().catch(err=>{console.error(err);process.exitCode=1;});
