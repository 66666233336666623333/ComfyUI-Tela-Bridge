import json
import unittest
import torch
from safetensors.torch import load
import continuation as c
import segments


def scene(i):
    return dict(prompt=f"<Picture 3> <Video 1> <Audio 1> scene {i}",
                images=[None, None, f"img{i}.png"], video=f"guide{i}.mkv", audio=f"ref{i}.wav")


def data():
    d=json.loads(segments.DEFAULT)
    d.update(continuation="independent",count=2,segment_frames=107,overlap_frames=22,
             window_blend="pin",window_rope="local",scenes=[scene(1),scene(2)])
    return d


class TestContinuation(unittest.TestCase):
    def test_remux_fingerprint(self):
        import io
        import av
        import numpy as np
        def make(color):
            buf=io.BytesIO()
            with av.open(buf,mode="w",format="matroska") as dst:
                stream=dst.add_stream("ffv1",rate=24)
                stream.width=stream.height=32
                stream.pix_fmt="yuv420p"
                frame=av.VideoFrame.from_ndarray(np.full((32,32,3),color,dtype=np.uint8),format="rgb24")
                dst.mux(stream.encode(frame))
                dst.mux(stream.encode())
            return c.digest([("ref",("ref.mkv",buf.getvalue(),"video/x-matroska"))])
        self.assertEqual(make(12),make(12))
        self.assertNotEqual(make(12),make(144))

    def test_mixed(self):
        d=segments.patch(data(),dict(scenes={"2":dict(frames=141,audio="other.wav")}))
        p=segments.plan(d)
        self.assertEqual(p["timing"]["frames"],226)
        self.assertEqual(p["timing"]["ranges"][1]["start"],85)
        self.assertEqual(p["parts"][1]["files"],[("img2.png","image"),("guide2.mkv","video"),("other.wav","audio")])
        self.assertEqual(p["plan"][1]["pictures"],[1])
        self.assertIn("<Picture 1>",p["plan"][1]["prompt"])
        self.assertNotIn("scene 1",p["plan"][1]["prompt"])

    def test_agent_report(self):
        import importlib.util
        from pathlib import Path
        path=Path(__file__).resolve().parents[1]/"skills/tela-h3/scripts/direction.py"
        spec=importlib.util.spec_from_file_location("direction",path)
        direction=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(direction)
        d=data()
        patch={"scenes":{"2":{"frames":141,"audio":"other.wav"}}}
        timing=segments.timeline.layout(direction.schedule(d,patch))
        info=direction.report(timing,segments.patch(d,patch))
        second=info["scenes"][1]
        self.assertEqual(second["carry"],[85,107])
        self.assertEqual(second["new"],[107,226])
        self.assertTrue(second["audio"] and second["video"])
        self.assertEqual(second["pictures"],{"3":1})
        self.assertEqual(second["windows"],[dict(span=[85,226],local_new=[22,141])])

    def test_invalid(self):
        for change in (dict(continuation='unknown'),dict(continuation='native'),dict(control_mode='keyframes'),
                       dict(scenes={'2':dict(audio=None)}),dict(window_blend='average')):
            with self.assertRaises(ValueError):
                segments.plan(segments.patch(data(),change))

    def test_prefix(self):
        self.assertEqual(c.span(107,107,22),(7,36))
        self.assertEqual(c.span(124,107,22),(7,37))
        v=torch.randn(1,24,32,8,8)
        a=dict(audio_scaled=torch.randn(1,32,2,178),audio_scale=torch.tensor([4.]))
        payload=c.prefix(v,a,7,36)
        x=load(payload)
        self.assertTrue(torch.equal(x['video'],v[:,:,-7:]))
        self.assertTrue(torch.equal(x['audio_scaled'],a['audio_scaled'][...,-36:]))
        c.verify(v,a,payload,7,36,tail=True)
        v[0,0,-1,0,0]+=1
        with self.assertRaises(RuntimeError):
            c.verify(v,a,payload,7,36,tail=True)

    def test_pcm_once(self):
        # 2 x 107 frames have 178 decoded ticks each. Padding both clips
        # independently would insert 267 samples of silence at the join.
        wave=torch.ones(1,2,178*800)
        original=wave.clone()
        out=[]
        c.append_pcm(out,wave,178,0)
        c.append_pcm(out,wave*0.5,178,36)
        joined=torch.cat(out,dim=-1)
        self.assertEqual(joined.shape,(1,2,256000))
        self.assertTrue(torch.equal(original,wave))
        self.assertGreaterEqual(joined.min().item(),.5)
        self.assertLess(joined.diff().abs().max().item(),.001)
        self.assertTrue((joined[...,178*800-800:]==.5).all())
        with self.assertRaises(ValueError):
            c.append_pcm(out,wave[...,:-1],178,36)

    def test_four_scenes_mixed_carry_and_cache(self):
        # The third carry is longer than the second scene's new region.
        d=data()
        d["scenes"]=[dict(scene(i),frames=f,overlap_frames=o) for i,(f,o) in
                     enumerate([(124,22),(107,90),(141,90),(107,39)],1)]
        d["count"]=4
        plan=segments.plan(d)
        timeline=plan["timing"]
        calls=[]
        def refs(part):
            return [("ref",(path,path.encode(),"image/png")) for path,_ in part["files"]]
        def invoke(server,cfg,files,*,prefix,engine,native_pcm=False,latent=None):
            i=cfg["seed"]
            f=cfg["frames"]
            calls.append((i,latent is not None))
            v=torch.full((1,24,f//17*5+2,2,2),float(i))
            a=torch.full((1,32,2,c.tick(f,40)),float(i))
            job=dict(video_decodes=0,engine_id=engine)
            if latent is not None:
                local=load(latent)
                self.assertEqual(local["video"].shape,v.shape)
                self.assertEqual(local["audio_scaled"].shape,a.shape)
                v=local["video"]+10
            if prefix:
                head=load(prefix)
                v[:,:,:head["video"].shape[2]]=head["video"]
                a[...,:head["audio_scaled"].shape[-1]]=head["audio_scaled"]
            if latent is not None:
                return {"samples":v},job
            self.assertTrue(native_pcm)
            pcm=torch.ones(1,2,a.shape[-1]*800)
            return ({"samples":v},dict(waveform=pcm,sample_rate=32000),
                    dict(audio_scaled=a,audio_scale=torch.tensor([1.])),None),job
        config=dict(audio="generate",seed=1)
        server=dict(url="http://unit.invalid")
        self.addCleanup(c._cache.clear)
        args=(server,plan,config,"test-engine",invoke,refs,lambda:None)
        video,pcm,ctx,audio,_=c.generate(*args)
        self.assertEqual(len(calls),4)
        self.assertEqual(pcm["waveform"].shape[-1],c.tick(timeline["frames"],32000))
        self.assertEqual(audio["samples"].shape[-1],c.tick(timeline["frames"],40))
        for i,r in enumerate(timeline["ranges"],1):
            end=r["end"]//17*5+2
            self.assertEqual(video["samples"][0,0,end-1,0,0].item(),float(i))
        result=c.refine(server,ctx,video["samples"],config,invoke,refs,lambda:None)
        self.assertTrue(torch.equal(result["samples"],video["samples"]+10))
        self.assertEqual(len(calls),8)
        c.generate(*args)
        self.assertEqual(len(calls),8)
        plan["parts"][-1]["files"][0]=("replacement.png","image")
        with self.assertRaisesRegex(RuntimeError,"第 4 段参考已改变"):
            c.refine(server,ctx,video["samples"],config,invoke,refs,lambda:None)
        calls.clear()
        c.generate(*args)
        self.assertEqual(calls,[(4,False)])

    def test_clock(self):
        for rate in (40,32000):
            total=107
            n=c.tick(total,rate)
            for length,overlap in [(107,22),(141,39),(175,90),(107,73)]:
                end=total+length-overlap
                n+=c.tick(end,rate)-c.tick(total,rate)
                total=end
                self.assertEqual(n,c.tick(total,rate))
