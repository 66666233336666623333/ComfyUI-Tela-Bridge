$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Push-Location $root
try {
    $uri = 'http://127.0.0.1:8765/h3/status'
    $info = $null
    try { $info = Invoke-RestMethod $uri -TimeoutSec 4 } catch {}
    if ($info) {
        if ($info.latent_protocol -ne 1 -or $info.av_prefix -ne 1 -or !$info.conditioning) {throw 'Another Tela build is already running'}
        $info
        return
    }
    if (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) {throw 'Port 8765 is busy'}
    $conda = 'C:\ProgramData\anaconda3\Scripts\conda.exe'
    if (!(Test-Path $conda)) { $conda = (Get-Command conda.exe).Source }
    $exe = '.\Tela-runtime\bridge\bin\tela.exe'
    if (!(Test-Path $exe)) {throw 'Build or install Tela Bridge first'}
    $env:TELA_MODELS = './Tela-runtime/models'
    $env:COMFYUI_MODELS = './Comfyui/models'
    $env:TELA_CACHE = './Tela-runtime/cache'
    $env:TELA_OUTPUT_DIR = './Tela-runtime/output'
    $env:PATH = "$env:CUDA_PATH\bin\x64;$env:CUDA_PATH\bin;$root\Tela-runtime\ffmpeg-9.1-essentials_build\bin;$env:PATH"
    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    $env:HF_ENDPOINT = 'https://hf-mirror.com'
    $env:CUDA_CACHE_PATH = "$root\Tela-runtime\cache"
    $env:CONDA_NOTIFY_OUTDATED_CONDA = 'false'
    $log = ".\Tela-runtime\logs\serve-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
    foreach ($dir in 'logs','cache','output') { New-Item -Force -ItemType Directory -Path (Join-Path "$root\Tela-runtime" $dir) | Out-Null }
    $cmd = 'run -n tela --no-capture-output .\Tela-runtime\bridge\bin\tela.exe serve --listen 127.0.0.1:8765 --checkpoint minimax-h3-ref2va-nvfp4.safetensors --text-encoder qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors --video-vae minimax_h3_video_vae_int8_convrot.safetensors --video-vae-decode minimax_h3_video_vae_int8_convrot.safetensors --audio-vae minimax_h3_audio_vae_fp32.safetensors --tokenizer ./Tela-src/native/assets/qwen2-tokenizer --lora minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors:1.0:branch --steps 8 --ref-tokens full --preload-codecs off --encode-cache on --preview off'
    $p = Start-Process -WindowStyle Hidden -FilePath $conda -ArgumentList $cmd -WorkingDirectory $root `
        -RedirectStandardOutput "$log.stdout.log" -RedirectStandardError "$log.stderr.log" -PassThru
    for ($i=0; $i -lt 150; $i++) {
        Start-Sleep -Seconds 2
        if ($p.HasExited) { Get-Content "$log.stderr.log" -Tail 12; throw "Startup failed. See $log.stderr.log" }
        try { $info = Invoke-RestMethod $uri -TimeoutSec 3 } catch { continue }
        if ($info.ready -and $info.conditioning -and $info.av_prefix -eq 1) { $info; return }
    }
    throw "Still starting. Check $log.stderr.log"
} finally { Pop-Location }
