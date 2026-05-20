$ErrorActionPreference = "Stop"

Set-Location -LiteralPath $PSScriptRoot

$py311 = "C:\Users\86195\AppData\Local\Python\bin\python3.11.exe"
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$envFile = Join-Path $PSScriptRoot ".env"
$envExample = Join-Path $PSScriptRoot ".env.example"

if (-not (Test-Path $venvPy)) {
    Write-Host "[setup] Creating virtual environment..."
    if (Test-Path $py311) {
        & $py311 -m venv .venv
    } else {
        & py -3.11 -m venv .venv
    }
}

if (-not (Test-Path $venvPy)) {
    throw "[error] Failed to create .venv. Please install Python 3.11 first."
}

if (-not (Test-Path $envFile)) {
    Copy-Item -LiteralPath $envExample -Destination $envFile
    Write-Host "[setup] Created .env from .env.example"
}

Write-Host "[setup] Checking API dependencies..."
& $venvPy -c "import fastapi, uvicorn, duckdb, pandas" *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[setup] Installing requirements..."
    & $venvPy -m pip install --upgrade pip
    & $venvPy -m pip install -r requirements.txt
}

Write-Host "[run] Starting API server at http://localhost:8000 ..."
& $venvPy -m uvicorn api_server:app --host 0.0.0.0 --port 8000
