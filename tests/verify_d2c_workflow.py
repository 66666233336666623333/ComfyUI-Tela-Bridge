"""Submit a separate two-scene test graph without changing the user's saved workflow."""
from pathlib import Path
import os, sys, json, time
import requests
import av

root=Path(__file__).resolve().parents[2]
out=root/"Tela-runtime/smoke/d2c-20261209"
url=os.getenv("TELA_COMFY_URL","http://127.0.0.1:8188")
client=requests.Session()
client.trust_env=False
def get(route):
    r=client.get(url+route,timeout=15)
    r.raise_for_status()
    return r.json()
def post(route,payload):
    r=client.post(url+route,json=payload,timeout=60)
    if not r.ok: raise RuntimeError(r.text[:1800])
    return r.json()
def dump(name,data):
    (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
def export_ui(api):
    """Preserve all factory links. Only the test parameters change."""
    graph=json.loads((root/"ComfyUI-Tela-Bridge/workflows/Tela-H3.json").read_bytes())
    nodes={str(n["id"]):n["widgets_values"] for n in graph["nodes"] if "widgets_values" in n}
    for node,mapping in {"19":{0:"timeline_data"},"4":{0:"resolution",3:"steps"},
                         "5":{0:"use_3d",1:"scale"},"6":{2:"steps",5:"denoise"},
                         "10":{0:"filename_prefix"}}.items():
        for index,field in mapping.items():
            nodes[node][index]=api[node]["inputs"][field]
    dump("D2C-test.json",graph)


def run():
    story=json.loads((out/"story.json").read_bytes())
    checked=post("/tela_bridge/timeline/edit",dict(data=story,patch={}))
    assert checked["timing"]["independent"] and checked["timing"]["frames"]==192
    dump("preflight.json",checked)
    api=json.loads((root/"ComfyUI-Tela-Bridge/tools/Tela-H3.api.json").read_bytes())
    api["19"]["inputs"]["timeline_data"]=json.dumps(story,ensure_ascii=False)
    choices=get("/object_info/TelaBridgeStoryGenerate")["TelaBridgeStoryGenerate"]["input"]["required"]["resolution"][0]
    res=next(x for x in choices if "640×640" in x)
    api["4"]["inputs"].update(resolution=res,steps=8)
    api["5"]["inputs"].update(scale=1.25,use_3d=True)
    api["6"]["inputs"].update(steps=3,denoise=.25)
    api["10"]["inputs"]["filename_prefix"]="video/D2C/AV-8s"
    dump("test.api.json",api)
    export_ui(api)
    q=get('/queue')
    if q['queue_running'] or q['queue_pending']:raise RuntimeError("ComfyUI is busy")
    status=client.get("http://127.0.0.1:8765/h3/status",timeout=8).json()
    assert status["av_prefix"] and not status["jobs_in_progress"] and not status["jobs_queued"]
    ticket=post("/prompt",dict(prompt=api))
    dump('ticket.json',ticket)
    key=ticket["prompt_id"]
    print("SUBMITTED",key,res,flush=True)
    for _ in range(1800):
        r=get("/history/"+key).get(key)
        if r:break
        time.sleep(2)
    else: raise TimeoutError(key)
    dump("history.json",r)
    if not r['status']['completed']:
        errors=[msg[1] for msg in r['status']['messages'] if msg[0]=='execution_error']
        raise RuntimeError([(e['node_id'],e['exception_message'][:900]) for e in errors])
    files=[entry for seq in r["outputs"]["10"].values() if isinstance(seq,list) for entry in seq
           if isinstance(entry,dict) and entry.get("filename","").endswith(".mp4")]
    assert files, r["outputs"]["10"]
    path=root/"Comfyui/output"/files[0]["subfolder"]/files[0]["filename"]
    with av.open(str(path)) as f:
        v=f.streams.video[0];a=f.streams.audio[0]
        info=dict(path=str(path),frames=v.frames,width=v.width,height=v.height,fps=float(v.average_rate),
                  video_s=float(v.duration*v.time_base),audio_s=float(a.duration*a.time_base),rate=a.rate)
        dump("output.json",info)
        assert info["frames"]==192 and info["fps"]==24 and info["width"]==info["height"]==800
        assert abs(info["audio_s"]-info["video_s"])<=1/24
    print("PASS",info)
if __name__=="__main__":run()
