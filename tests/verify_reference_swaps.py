"""Fixed-seed, one-factor GPU controls. Run after verify_continuation.py."""
import json
import requests
from verify_continuation import OUT, ASSETS, API, URI, engine, submit, common, texts
from continuation import prefix, verify


def read(i):
    return [("ref", ("reference."+ext, (ASSETS/f"part{i}.{ext}").read_bytes(), mime))
            for ext, mime in (("png","image/png"), ("mkv","video/x-matroska"), ("wav","audio/wav"))]


def run():
    client=requests.Session()
    client.trust_env=False
    server=client.get(URI+"/h3/status",timeout=10).json()
    assert server["engine_id"]==engine and not server["jobs_in_progress"] and not server["jobs_queued"]
    cfg=dict(model=API["2"]["inputs"]["model"],width=256,height=256,frames=107,steps=2,
             loras=[dict(name=API["3"]["inputs"]["name_1"],weight=1.)],
             seed=1494,negative_prompt="",cfg=1.,sampler="lcm",audio="generate")
    one,two=read(1),read(2)
    v,_,a,_=submit("swap_source",dict(cfg,prompt=common+" "+texts[0]),one)
    data=prefix(v["samples"],a,7,36)
    cfg.update(seed=1495,prefix_frames=22,history_frames=107,
               prompt=common+" The ball from <Picture 1> follows <Video 1>. A steady note like <Audio 1>.")
    stats={}
    for i,role in enumerate(["base","repeat","image","video","audio"]):
        refs=two.copy()
        if i>=2:
            refs[i-2]=one[i-2]
        v,_,a,_=submit("swap_"+role,cfg,refs,prefix=data)
        verify(v["samples"],a,data,7,36)
        sample=(v["samples"][:,:,7:],a["audio_scaled"][...,36:])
        if i==0:
            ref=sample
            continue
        stats[role]={}
        for target,x,y in zip(("video","audio"),sample,ref):
            delta=(x-y).abs()
            stats[role][target]=dict(mean=delta.mean().item(),maximum=delta.max().item())
        print(role,stats[role],flush=True)
        (OUT/"swaps.json").write_text(json.dumps(stats,indent=2),encoding="utf8")
    for role in ("image","video","audio"):
        key="audio" if role=="audio" else "video"
        assert stats[role][key]["mean"] > 2*stats["repeat"][key]["mean"]
    print("PASS single-input swaps with fixed seed, prompt, prefix and other references",flush=True)


if __name__=="__main__":
    run()
