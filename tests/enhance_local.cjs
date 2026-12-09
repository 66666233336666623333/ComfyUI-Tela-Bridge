// Opt-in integration test. Submits exactly one real local TextGenerateV2 job with synthetic text.
const {chromium} = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");

async function main() {
    const [url, clip, screenshot] = process.argv.slice(2);
    if (!url || !clip) throw Error("Usage: node tests/enhance_local.cjs COMFY_URL TEXT_ENCODER [SCREENSHOT]");
    const browser = await chromium.launch({headless:true, executablePath:process.env.TELA_TEST_BROWSER ||
        (process.platform === "win32" ? "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" : undefined),
        args:["--disable-gpu","--disable-background-networking","--no-first-run","--no-proxy-server"]});
    try {
        const page=await browser.newPage({viewport:{width:1440,height:1050}});
        const origin = new URL(url).origin;
        const q = await (await page.request.get(url+"/queue")).json();
        assert.equal(q.queue_pending.length+q.queue_running.length,0,"ComfyUI busy");
        let submitted=0;
        await page.route("**/*", async route => {
            const req=route.request(), u=new URL(req.url());
            if (u.origin !== origin && /^https?:$/.test(u.protocol)) return route.abort();
            if (req.method()==="GET" || u.pathname.endsWith("/tela_bridge/timeline/preview")) return route.continue();
            if (req.method()==="POST" && u.pathname.endsWith("/prompt") && submitted===0) {
                const p=req.postDataJSON().prompt;
                assert.deepEqual(Object.values(p).map(n=>n.class_type),["CLIPLoader","TextGenerateV2","TelaBridgePromptOutput"]);
                assert.equal(p["1"].inputs.clip_name,clip);
                assert.ok(p["2"].inputs.prompt.endsWith("小猫抬起头。"));
                submitted++;
                return route.continue();
            }
            return route.fulfill({json:{}});
        });
        page.on("response",async r=>{
            if (r.url().endsWith("/prompt") && r.request().method()==="POST")
                console.log("prompt",r.status(),(await r.text()).slice(0,600));
        });
        await page.goto(url,{waitUntil:"domcontentloaded"});
        await page.waitForFunction(()=>window.app?.graph&&window.LiteGraph?.registered_node_types?.TelaBridgeTimeline);
        const g=JSON.parse(fs.readFileSync(path.resolve(__dirname,"../workflows/Tela-H3.json")));
        await page.evaluate(async graph=>{
            await app.loadGraphData(graph);
            app.canvas.ds.scale=.8;
            app.canvas.ds.offset=[-275,36];
            app.canvas.setDirty(true,true);
        },g);
        const field=k=>page.locator('.tela-timeline [data-k="'+k+'"]');
        const opt=k=>page.locator('dialog.tela-enhance [name="'+k+'"]');
        await field("common").fill("午后，室内。");
        await field("prompt").fill("小猫抬起头。");
        await field("enhancer").selectOption("local");
        await field("settings").click();
        await opt("clip").selectOption(clip);
        await opt("save").click();
        await page.waitForFunction(()=>document.querySelector('[data-k="duration"]')?.textContent.includes("8.000"));
        await field("enhance").click();
        await page.waitForFunction(()=>document.querySelector('dialog.tela-enhance [name="draft"]') ||
            !document.querySelector('.tela-timeline [data-k="enhancer"]').disabled, null, {timeout:620000});
        assert.equal(submitted,1);
        if (!await opt("draft").count()) throw Error(await field("enhanceStatus").textContent());
        const answer=await opt("draft").inputValue();
        assert.ok(answer.length>5);
        if (screenshot) await page.screenshot({path:screenshot});
        await opt("apply").click();
        assert.equal(await field("prompt").inputValue(),answer);
        console.log("PASS",clip,answer);
    } finally { await browser.close(); }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
