$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$modelDir = New-Item -ItemType Directory -Force (Join-Path $root 'data/raw/qwen')
$runtime = New-Item -ItemType Directory -Force (Join-Path $root 'data/raw/llama')
$modelPath = Join-Path $modelDir 'model.gguf'
$zipPath = Join-Path $runtime 'runtime.zip'
$binary = Join-Path $runtime 'llama-server.exe'

function Get-VerifiedFile($url, $path, $digest) {
    if ((Test-Path -LiteralPath $path) -and ((Get-FileHash $path).Hash -eq $digest)) { return }
    $staged = "$path.partial"
    Invoke-WebRequest -Uri $url -OutFile $staged
    if ((Get-FileHash $staged).Hash -ne $digest) { throw "Download checksum failed: $path" }
    Move-Item -LiteralPath $staged -Destination $path -Force
}

$modelURL = 'https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf?download=true'
Get-VerifiedFile $modelURL $modelPath '6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e'
if (!(Test-Path -LiteralPath $binary)) {
    $release = Invoke-RestMethod 'https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b12921'
    $asset = $release.assets | Where-Object name -eq 'llama-b12921-bin-win-cpu-x64.zip'
    Get-VerifiedFile $asset.browser_download_url $zipPath ($asset.digest -replace '^sha256:', '')
    Expand-Archive -LiteralPath $zipPath -DestinationPath $runtime -Force
}
try { $models = Invoke-RestMethod 'http://127.0.0.1:8093/v1/models' -TimeoutSec 2 } catch { $models = $null }
if ($models.data.id -contains 'course-qwen') { Write-Output 'course-qwen is ready'; return }
$opts = @('-m','data/raw/qwen/model.gguf','--alias','course-qwen','--host','127.0.0.1','--port','8093','-c','4096','-t','6','--parallel','1')
$service = Start-Process $binary -ArgumentList $opts -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardError (Join-Path $modelDir 'server.log') -RedirectStandardOutput (Join-Path $modelDir 'stdout.log')
for ($attempt=0; $attempt -lt 45; $attempt++) {
    if ($service.HasExited) { throw "Model service stopped. See data/raw/qwen/server.log" }
    try {
        if ((Invoke-RestMethod 'http://127.0.0.1:8093/health' -TimeoutSec 2).status -eq 'ok') {
            Write-Output "course-qwen is ready (PID $($service.Id))"; return
        }
    } catch {}
    Start-Sleep -Seconds 1
}
throw 'Model service readiness timeout'
