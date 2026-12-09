# Run from an x64 Native Tools prompt with CUDA, CMake and Ninja on PATH.
[CmdletBinding()]
param([string]$Source, [string]$Build, [int]$Jobs=4, [int]$Architecture=120)
$ErrorActionPreference = 'Stop'
$base = Split-Path $PSScriptRoot -Parent
if (!$Source) { $Source = Join-Path $base 'Tela-src' }
if (!$Build) { $Build = Join-Path $base 'Tela-runtime\build' }
foreach ($tool in 'cl.exe','nvcc.exe','cmake.exe','ninja.exe','ctest.exe') {
    if (!(Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Missing $tool on PATH" }
}
if ($Jobs -lt 1) { throw 'Jobs must be positive' }
$oldCL=$env:CL
$oldFlags=$env:NVCC_PREPEND_FLAGS
try {
    $env:CL="$oldCL /Zc:preprocessor /utf-8"
    $env:NVCC_PREPEND_FLAGS="$oldFlags --use-local-env"
    cmake -G Ninja -S (Join-Path $Source 'native') -B $Build -DCMAKE_BUILD_TYPE=Release "-DCMAKE_CUDA_ARCHITECTURES=$Architecture" -DH3_TESTS=ON -DCMAKE_CXX_COMPILER=cl
    if ($LASTEXITCODE) { throw 'Configuration failed' }
    cmake --build $Build --target h3-cli test_engine_pack test_engine_request test_engine_serve test_engine_window_plan -j $Jobs
    if ($LASTEXITCODE) { throw 'Build failed' }
    ctest --test-dir $Build -R '^engine_(pack|request|serve|window_plan)$' --no-tests=error --output-on-failure
    if ($LASTEXITCODE) { throw 'Native tests failed' }
    Write-Host "Candidate $Build\tela.exe. Check skipped tests. The installed service was not changed."
} finally {
    $env:CL=$oldCL
    $env:NVCC_PREPEND_FLAGS=$oldFlags
}
