"""Synthetic tensors only. Check the public replay format without opening a GPU model."""
from pathlib import Path
import sys
import torch
import safetensors.torch as st

root = Path(__file__).resolve().parents[2]
out = root/'Tela-runtime/smoke/d2c-20261209'
out.mkdir(parents=True,exist_ok=True)
sys.path[:0] = [str(root / 'Comfyui'), str(root / 'references' / 'ComfyUI-Mie-Tela')]
from comfy.cli_args import args
args.cpu = True
from refine_request import build_request

torch.manual_seed(1494)
for scene in (1, 2):
    video = torch.zeros(1,24,32,8,8)
    audio = torch.zeros(1,32,2,178)
    if scene == 2:
        video[:,:,:7] = 0.375
        audio[...,:36] = -0.125
    refs = [dict(kind='image', latent=torch.full((1,24,1,8,8),float(scene)), latent_h=8, latent_w=8),
            dict(kind='video', latent=torch.full((1,24,7,8,8),float(scene+2)), latent_h=8, latent_w=8, latent_t=7, ref_audio_t=0),
            dict(kind='audio', audio_latent=torch.full((1,32,2,37),float(scene+4)), ref_audio_t=37)]
    meta = dict(minimax_refs=refs, minimax_visual_cond_noise_aug=1., minimax_audio_cond_noise_aug=1.)
    tensors = build_request(video, audio, [(torch.zeros(1,12,5120),meta)], torch.tensor([1.,0.]),1494+scene)
    for key in ('video','audio'):
        tensors['mask_'+key] = torch.ones_like(tensors[key])
    if scene == 2:
        tensors['mask_video'][:,:7] = 0.
        tensors['mask_audio'][...,:36] = 0.
    st.save_file(tensors,str(out / f'scene{scene}.safetensors'))
    print('scene',scene,'layout',tensors['segments'].tolist())
