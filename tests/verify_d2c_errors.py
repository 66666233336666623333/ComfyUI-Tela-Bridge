"""Verify malformed HTTP requests are rejected before they can occupy the engine."""
import json
import requests

def run():
    client=requests.Session()
    client.trust_env=False
    base="http://127.0.0.1:8765/h3/"
    def status():
        return client.get(base+"status",timeout=5).json()
    s=status()
    assert s["av_prefix"]==s["packed_request"]==1
    valid=dict(width=256,height=256,frames=107,steps=2)
    cfg=dict(valid,prompt="test",audio="generate",history_frames=107,prefix_frames=22)
    cases=[("generate",cfg,[]),("generate",dict(cfg,prefix_frames=107),["prefix"]),
           ("generate",dict(cfg,audio="forced"),["prefix"]),
           ("generate",dict(cfg,window_frames=107),["prefix"]),
           ("generate",dict(cfg,history_frames=106),["prefix"]),
           ("refine",cfg,["prefix"]),("request",valid,[]),
           ("request",cfg,["request"]),("request",dict(valid,width=257),["request"]),
           ("request",valid,["request","prefix"])]
    for route,data,parts in cases:
        files=[("config",(None,json.dumps(data),"application/json"))]
        files.extend((p,(p+".safetensors",b"invalid","application/octet-stream")) for p in parts)
        r=client.post(base+route,files=files,timeout=15)
        assert r.status_code==400,(route,r.status_code,r.text[:150])
    assert status()["engine_id"]==s["engine_id"]
    print("PASS",len(cases),"invalid uploads rejected, engine unchanged")

if __name__=="__main__":
    run()
