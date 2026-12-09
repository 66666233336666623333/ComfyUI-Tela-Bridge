"""Measure decoded frames and sound around the 107-frame cut in the two-scene reference test."""
import json
from pathlib import Path

import av
import numpy as np

out=Path(__file__).resolve().parents[2]/"Tela-runtime/smoke/d2c-20261209"


def describe():
    meta=json.loads((out/"output.json").read_bytes())
    cut=107
    rows=[]
    prev=None
    with av.open(meta["path"]) as f:
        for i,frame in enumerate(f.decode(video=0)):
            rgb=frame.reformat(width=200,height=200,format="rgb24").to_ndarray().astype(np.float32)
            r,g,b=rgb.transpose(2,0,1)
            red=(r>g+45)&(r>b+45)
            blue=(b>r+45)&(b>g+25)
            mask=red|blue
            x=np.nonzero(mask)[1]
            rows.append(dict(frame=i,red=float(red.mean()),blue=float(blue.mean()),
                             center_x=float(x.mean()/2) if len(x)>20 else None,
                             delta=float(np.abs(rgb-prev).mean()) if prev is not None else 0.))
            prev=rgb
    assert len(rows)==192
    with av.open(meta["path"]) as f:
        samples=np.concatenate([a.to_ndarray() for a in f.decode(audio=0)],axis=-1)
    rate=meta["rate"]
    mark=round(cut*rate/24)
    def audio(a,b):
        mono=samples[:,a:b].mean(axis=0).astype(np.float64)
        spec=np.abs(np.fft.rfft(mono*np.hanning(len(mono))))
        freq=np.fft.rfftfreq(len(mono),d=1./rate)
        def peak(hz):
            return round(float(spec[np.abs(freq-hz)<5].max(initial=0)/max(spec.max(),1e-9)),5)
        return dict(rms=round(float(np.mean(mono**2)**.5),6),
                    peak_hz=round(float(freq[spec.argmax()]),2),rel330=peak(330),rel660=peak(660))
    def summary(part):
        return {key: round(float(np.mean([row[key] for row in part])),5) for key in ("red","blue","delta")}
    changes=[row["delta"] for row in rows[1:]]
    data=dict(first=summary(rows[:cut]),second=summary(rows[cut:]),cut_delta=rows[cut]["delta"],
              median_delta=float(np.median(changes)),p95_delta=float(np.percentile(changes,95)),
              first_audio=audio(rate//2,mark-rate//4),second_audio=audio(mark+rate//4,8*rate-rate//4),
              cut_step=float(np.abs(samples[:,mark]-samples[:,mark-1]).max()),
              cut_audio_rms_5ms=[audio(mark+k*rate//200,mark+(k+1)*rate//200)["rms"] for k in range(-5,5)])
    print(json.dumps(data,indent=2))
    (out/"inspection.json").write_text(json.dumps(dict(summary=data,frames=rows),indent=2),encoding="utf8")


if __name__=="__main__":
    describe()
