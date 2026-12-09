"""Integration fixtures and direct GPU checks for D2-C. Run from the Bridge project root."""
import os, json, sys
from pathlib import Path
from types import SimpleNamespace
from fractions import Fraction
import torch
from safetensors.torch import save

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'ComfyUI-Tela-Bridge'))
import protocol, media
URI='http://127.0.0.1:8765'
os.environ['NO_PROXY']='localhost,127.0.0.1'
API=json.loads((ROOT/'ComfyUI-Tela-Bridge/tools/Tela-H3.api.json').read_bytes())
OUT=ROOT/'Tela-runtime/smoke/d2c-20261209'
ASSETS=ROOT/'Comfyui/input/TelaBridge/D2C'
OUT.mkdir(exist_ok=True,parents=True)
ASSETS.mkdir(exist_ok=True,parents=True)
engine=protocol.status(URI)['engine_id']
def guide(i):
    # Analytic RGB and PCM references with deliberately different motion, colour and tone.
    t=torch.arange(107)[:,None,None]
    y=torch.arange(192)[None,:,None]
    x=torch.arange(192)[None,None,:]
    cx=(32+t*.96) if i==1 else (114+t*.96).where(t<22,135-(t-22)*1.17)
    cy=92+12*torch.cos(t/12.)
    ball=(x-cx)**2+(y-cy)**2<26**2
    color=torch.tensor([.96,.17,.06] if i==1 else [.1,.34,.99])
    rgb=torch.where(ball[...,None],color,torch.tensor([.94,.90,.78]))
    wav=.12*torch.sin(2*torch.pi*(330. if i==1 else 660.)*torch.arange(142667,dtype=torch.float64)/32000)
    clip=SimpleNamespace(images=rgb,frame_rate=Fraction(24))
    refs=[next(media.pictures(rgb[45:46])),media.movie(SimpleNamespace(get_components=lambda:clip)),
          media.sound(dict(waveform=wav.float()[None,None,:],sample_rate=32000))]
    for kind,(_,(_,data,_)) in zip(['png','mkv','wav'],refs):
        (ASSETS/f'part{i}.{kind}').write_bytes(data)
    return refs
texts=['The glossy red ball from <Picture 1> rolls slowly from left to right following <Video 1>. A soft low note like <Audio 1>.',
       'The rolling ball slows, turns glossy blue like <Picture 1>, and rolls back to the left following <Video 1>. The note rises like <Audio 1>.']
common='A single uninterrupted studio shot, warm ivory background. Fixed camera, smooth movement, soft shadows.'
def story():
    rows=[dict(prompt=texts[i-1],images=[f'TelaBridge/D2C/part{i}.png'],video=f'TelaBridge/D2C/part{i}.mkv',
               audio=f'TelaBridge/D2C/part{i}.wav') for i in (1,2)]
    return dict(version=1,count=2,common_prompt=common,scenes=rows,media_mode='files',control_mode='references',
        continuation='independent',segment_frames=107,overlap_frames=22,window_blend='pin',window_rope='local')
def submit(name,conf,refs,**kw):
    print('START',name,flush=True)
    result,job=protocol.submit(URI,conf,refs,900,lambda p:None,lambda:None,engine=engine,**kw)
    assert job['video_decodes']==0 and job['engine_id']==engine
    (OUT/(name+'.json')).write_text(json.dumps(job,indent=2),encoding='utf8')
    return result
def run():
    base=dict(model=API['2']['inputs']['model'],width=128,height=128,frames=107,steps=1,loras=[])
    replay=OUT/'scene2.safetensors'
    if not replay.exists():
        raise RuntimeError("Run tests/make_packed_fixture.py first")
    v,p,a,_=submit('replay',base,[],packed=replay.read_bytes())
    assert (v['samples'][:,:,:7]==.375).all() and (a['audio_scaled'][...,:36]==-.5).all()
    print('PASS replay',p['waveform'].shape,flush=True)
    refs=[guide(1),guide(2)]
    (OUT/'story.json').write_text(json.dumps(story(),indent=2),encoding='utf8')
    base.update(width=256,height=256,steps=4,seed=1494,negative_prompt='',cfg=1.,sampler='lcm',audio='generate',
                loras=[dict(name=API['3']['inputs']['name_1'],weight=1.)])
    va,pa,aa,_=submit('a',dict(base,prompt=common+' '+texts[0]),refs[0])
    head=dict(video=va['samples'][:,:,-7:].contiguous(),audio_scaled=aa['audio_scaled'][...,-36:].contiguous(),audio_scale=aa['audio_scale'])
    payload=save(head)
    cfg=dict(base,prompt=common+' '+texts[1],history_frames=107,prefix_frames=22,seed=1495)
    vb,pb,ab,_=submit('b',cfg,refs[1],prefix=payload)
    def delta(a,b):return (a-b).abs().max().item()
    d=dict(video_max=delta(vb['samples'][:,:,:7],head['video']),audio_max=delta(ab['audio_scaled'][...,:36],head['audio_scaled']))
    print('RAW PREFIX',d,flush=True)
    assert not any(d.values()),d
    vr=submit('refine',dict(cfg,steps=2,sigmas=[.35,.2,0.],sampler='euler'),refs[1],
              prefix=payload,latent=protocol.refine_payload(vb['samples'],ab,107))
    d['refine_prefix_max']=delta(vr['samples'][:,:,:7],head['video'])
    d['refine_new_max']=delta(vr['samples'][:,:,7:],vb['samples'][:,:,7:])
    assert d['refine_prefix_max']==0 and d['refine_new_max']>0
    vc,pc,ac,_=submit('control',dict(cfg,seed=5335),refs[1],prefix=payload)
    d.update(control_video=delta(vc['samples'][:,:,:7],head['video']),control_audio=delta(ac['audio_scaled'][...,:36],head['audio_scaled']),
             new_video=delta(vc['samples'][:,:,7:],vb['samples'][:,:,7:]),new_audio=delta(ac['audio_scaled'][...,36:],ab['audio_scaled'][...,36:]))
    assert d['control_audio']==d['control_video']==0 and min(d['new_video'],d['new_audio'])>0
    (OUT/'metrics.json').write_text(json.dumps(d,indent=2),encoding='utf8')
    print('PASS',d,flush=True)
if __name__=='__main__': run()
