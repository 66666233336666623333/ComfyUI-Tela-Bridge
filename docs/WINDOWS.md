# Windows x64 · 安装、验证与排错 / Build and validation

[中文说明](../README.md) · [English](../README.en.md) · [Native patch manifest](../tela/manifest.json)

以下 PowerShell 示例面向已有 ComfyUI 的新工作区。默认根目录为短英文路径，可换成自己的目录。不要对运行中的生产实例执行覆盖安装。The commands assume a fresh workspace with an existing ComfyUI checkout and Python environment. Use an ASCII path for the CUDA build. Start in an x64 Visual Studio developer PowerShell with Git, Conda, CUDA, CMake and Ninja available. The scripts do not upgrade your driver or install PyTorch.

## 1　Layout / 目录

```text
C:\H3\
  Comfyui\                         existing ComfyUI checkout
  ComfyUI-Tela-Bridge\             this repository
  Tela-src\                        separate upstream clone with the patch
  Tela-runtime\                    build, bridge\bin, models, cache, logs
  references\ComfyUI-Mie-Tela\     optional reference for parity tests
```

The tested host used MSVC 19.44, Windows SDK 10.0.22621.0, CUDA Toolkit 13.4, SM 120 and an RTX 5090 D 32 GB. The original deployment used a local toolchain. The public build wrapper uses an initialized developer shell. Source parity and PowerShell syntax were verified, but a fresh-machine build of this wrapper has not been run. 这些是实测环境记录，不代表最低版本要求。

```powershell
Set-Location C:\H3
git clone https://github.com/66666233336666623333/ComfyUI-Tela-Bridge.git
git -c core.autocrlf=false clone --branch v0.5.1 https://github.com/sfumato-ai/tela.git Tela-src
git -C Tela-src switch -c bridge/d2c
$bridge = Join-Path $PWD 'ComfyUI-Tela-Bridge'
$py = (Get-Command python.exe).Source   # activate your ComfyUI environment first
& $py -c "import torch, requests, safetensors, PIL, av, numpy, aiohttp"
& $py "$bridge\tela\apply.py" .\Tela-src --check
& $py "$bridge\tela\apply.py" .\Tela-src
git -C Tela-src diff --cached --stat
git -C Tela-src write-tree
```

Expected tree / 预期源码树为 `ce2a2c67b798232e044c7847132e93918197861b`。脚本要求全新干净副本和准确基线，保留修改在暂存区，不会提交或推送。If a verification command fails, stop and inspect the error. Do not force-apply to another release. Read [license boundaries](../THIRD_PARTY_NOTICES.md) before redistributing a build.

## 2　Build / 编译

Install FFmpeg and FFprobe on PATH. If the `tela` Conda environment already exists, reuse it. Skip the first line in that case. The server is native and does not require a second Torch installation. If the ComfyUI Python check failed, install only the missing packages into its environment.

```powershell
conda create -n tela python=3.13 -y
Get-Command cl.exe,nvcc.exe,cmake.exe,ninja.exe,ctest.exe,ffmpeg.exe,ffprobe.exe
& "$bridge\Build-Windows.ps1" -Jobs 4 -Architecture 120
New-Item -ItemType Directory -Force .\Tela-runtime\bridge\bin | Out-Null
Copy-Item .\Tela-runtime\build\tela.exe .\Tela-runtime\bridge\bin\tela.exe -ErrorAction Stop
```

Only copy into a fresh destination or after intentionally stopping the old service and preserving its binary. 若 SDK 路径或 CUDA 编译器不对，先在开发者终端检查 PATH 与 CUDA_PATH。内存紧张可把 Jobs 调为 2。二进制由修改过的源码构建，不能拿旧 DLL 补齐新版 ABI。Two CTest programs need an external oracle at `H3_DATA/p01/crush-05mp/request.safetensors`. Skipped programs are not passes.

## 3　Models / 权重位置

Use your own authorized weights. They are not part of this repository. The launcher sets TELA_MODELS and COMFYUI_MODELS relative to the workspace and uses the tokenizer bundled in the pinned source. Check for stale Conda environment overrides with `conda env config vars list -n tela`. 请在本机核对输出，不公开环境内容。Use one physical copy of each weight.

| Where / 相对位置 | Expected file / 作用 |
|---|---|
| `Comfyui/models/diffusion_models/` | `minimax-h3-ref2va-nvfp4.safetensors` for startup. Optional `minimax-h3-fl2va-nvfp4.safetensors` for first/last-frame control |
| `Comfyui/models/text_encoders/` | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` |
| `Comfyui/models/vae/` | `minimax_h3_audio_vae_fp32.safetensors` for native audio and `minimax_h3_video_vae_fp16.safetensors` for ComfyUI video decode |
| `Tela-runtime/models/vae/` | `minimax_h3_video_vae_int8_convrot.safetensors` for the Tela launch configuration |
| `Comfyui/models/loras/` | `minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors`, optional `minimax_h3_fl2v_turbo_4step_v1.3_768p_comfyui_bf16.safetensors` |
| `Comfyui/models/latent_upscale_models/` | `minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors` or `minimax_h3_latent_upscaler_2d_conv_v1_bf16.safetensors`. Use the matching switch in 05 |
| `Tela-src/native/assets/qwen2-tokenizer/` | merges, vocabulary and configuration from the pinned checkout |

[H3 DiT](https://huggingface.co/sfumato-ai/MiniMax-H3-NVFP4/tree/main/dit) · [Comfy-Org H3](https://huggingface.co/Comfy-Org/MiniMax-H3) · [upscaler and supported weights](https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler)

以下示例仅下载缺失的 Ref2VA 和原生视频 VAE。其余权重按上表准备。These two commands do not install every model. Set HF_ENDPOINT before invoking the hf CLI. Verify model terms, exact layout and file integrity. Do not use a filename change to bypass an unsupported quantization layout.

```powershell
$env:HF_ENDPOINT = 'https://hf-mirror.com'
$hf = (Get-Command hf.exe).Source
& $hf download sfumato-ai/MiniMax-H3-NVFP4 dit/minimax-h3-ref2va-nvfp4.safetensors --local-dir .\Tela-runtime\models
& $hf download Comfy-Org/MiniMax-H3 vae/minimax_h3_video_vae_int8_convrot.safetensors --local-dir .\Tela-runtime\models
New-Item -ItemType Directory -Force .\Comfyui\models\diffusion_models | Out-Null
New-Item -ItemType HardLink -Path .\Comfyui\models\diffusion_models\minimax-h3-ref2va-nvfp4.safetensors -Target (Resolve-Path .\Tela-runtime\models\dit\minimax-h3-ref2va-nvfp4.safetensors).Path
```

The optional hard link assumes one NTFS volume and an absent destination. If the weight is already visible under diffusion_models, skip it. If hf is missing, install huggingface_hub with the chosen Python environment. Existing ComfyUI deployments may constrain dependency versions.

## 4　Link and run / 接入服务

Install the [original LBH nodes](https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler) and their dependencies in ComfyUI. The matching node names are `MinimaxH3LatentUpscalerNode2D` and `MinimaxH3LatentUpscaler3D`. Do not install a second copy of Bridge. Keep the sibling directory structure when using the test harness.

```powershell
New-Item -ItemType Junction -Path .\Comfyui\custom_nodes\ComfyUI-Tela-Bridge -Target $bridge
& "$bridge\Start-Tela.ps1"
Invoke-RestMethod http://127.0.0.1:8765/h3/status
& $py -B "$bridge\tools\prepare_example.py" quick --out .\quick.json
```

Restart ComfyUI when idle, refresh the browser and drag in quick.json. It needs no reference images, but it does need the models and the selected upscaler. The two segments total 192 frames at 24 fps. Save as `Tela Bridge/Tela-H3.json` for the default disk-based Agent reader. Live reads work with the open timeline. An API graph is exported by adding `--api` and using a different output name. No commands above submit a render. 未经确认不要覆盖同名工作流。确认 `ready=true`、`abi_version=4`、`latent_protocol=1`、`av_prefix=1` 和实际模型后再排队。

The main factory graph uses two optional showcase images. Replace both image slots and stored first/last-frame references, or prepare these assets separately. 选择原厂模板时可用下面的可选命令，已有素材不要覆盖。

```powershell
& $hf download sfumato-ai/tela-showcase --repo-type dataset canonical/refs/dama_sheet_final.png canonical/refs/dama_4mp_milan_cafe.png --revision f2dd692ab9d386d11350c8d310d8e1ca69183f45 --local-dir .\Tela-runtime\showcase
New-Item -ItemType Directory -Force .\Comfyui\input\TelaBridge | Out-Null
Copy-Item .\Tela-runtime\showcase\canonical\refs\dama*.png .\Comfyui\input\TelaBridge\
```

## 5　Agent and network / 主副机

The default live client connects to `http://127.0.0.1:8188`. From another PC, point TELA_COMFY_URL at the actual ComfyUI host. Keep Tela on the inference PC's loopback. The web UI and the Agent use the ComfyUI address. The node reaches Tela from the ComfyUI process. These are different connections. This does not require opening port 8765 on the LAN.

```powershell
$env:TELA_COMFY_URL = 'http://127.0.0.1:8188'
& $py "$bridge\skills\tela-h3\scripts\timeline.py" editors
& $py "$bridge\skills\tela-h3\scripts\timeline.py" read --live
& $py "$bridge\skills\tela-h3\scripts\timeline.py" plan --live --patch "$bridge\skills\tela-h3\references\multi.json"
```

Install the entire `skills/tela-h3` directory in your agent's skills directory if needed. Preserve the references, scripts and agents subdirectories. Plan checks timing. Check validates actual assets. Apply requires a live editor and its current revision. Read back before saving. Do not send credentials through timeline data. 直连 API 无身份认证，读写边界取决于网络可达性。接入不可信网络前请自行隔离服务。

## 6　Regression / 回归

From the workspace root with the ComfyUI Python interpreter selected, run the CPU tests first. To enable the optional sigma comparison, place [Mie-Tela at 59437ae](https://github.com/MieMieeeee/ComfyUI-Mie-Tela/tree/59437ae45615c0ba6011152aae1a7caf6d099def) under references. Its Python file is used as a reference only.

```powershell
& $py -B -m unittest discover -s "$bridge\tests" -v
ctest --test-dir .\Tela-runtime\build -R '^engine_(pack|request|serve|window_plan)$' --output-on-failure
```

Optional GPU checks write files under `Comfyui/input/TelaBridge/D2C` and `Tela-runtime/smoke/d2c-20261209`. Use a test workspace or back up previous outputs first. They require ComfyUI, the patched server and the Mie reference checkout. They submit jobs and consume GPU time. Do not run these while another user is rendering.

```powershell
& $py -B "$bridge\tests\make_packed_fixture.py"
& $py -B "$bridge\tests\verify_continuation.py"
& $py -B "$bridge\tests\verify_reference_swaps.py"
& $py -B "$bridge\tests\verify_d2c_workflow.py"
& $py -B "$bridge\tests\inspect_d2c_video.py"
```

- Missing model in 01 / 模型不可见 — check the service's `/v1/models` and local safetensors header separately. For a remote-only model use remote_model.
- Prefix requires one physical window / 显存装不下 — reduce resolution or shorten the segment. If refinement alone fails, lower 05 scale.
- Reference changed / 素材变更 — regenerate the affected stage and its dependants. Do not bypass the fingerprint check.
- PCM length error / 音频长度不符 — retain the native tensor lengths and logs. The 226-frame observation is an open issue documented in the [experiment report](EXPERIMENTS.zh-CN.md).
- A refused cross-origin web request is different from an authenticated API. Keep both services off the public internet.
