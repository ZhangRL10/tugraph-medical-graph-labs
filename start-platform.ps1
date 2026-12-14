param([switch]$Setup)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = '.\.venv\Scripts\python.exe'
    if (!(Test-Path $python)) {
        py -3.12 -m venv .venv
        if ($LASTEXITCODE) { throw 'Python 3.12 is required.' }
        $Setup = $true
    }
    if ($Setup -or !(Test-Path 'frontend\dist\index.html')) {
        & $python -m pip install -r requirements.txt
        if ($LASTEXITCODE) { throw 'Python dependencies failed.' }
        npm.cmd --prefix frontend ci
        if ($LASTEXITCODE) { throw 'Frontend dependencies failed.' }
        npm.cmd --prefix frontend run build
        if ($LASTEXITCODE) { throw 'Frontend build failed.' }
    }
    docker compose --profile qa up -d --wait
    if ($LASTEXITCODE) { throw 'Start Docker Desktop and retry.' }
    & .\experiments\start-model.ps1
    $env:OPENBLAS_NUM_THREADS = '1'
    & $python experiments/serve.py
    if ($LASTEXITCODE) { throw 'Check the platform port and the server log.' }
} finally {
    Pop-Location
}
