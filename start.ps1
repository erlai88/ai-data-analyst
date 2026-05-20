$ErrorActionPreference = "Stop"

Set-Location -LiteralPath $PSScriptRoot

$py311 = "C:\Users\86195\AppData\Local\Python\bin\python3.11.exe"
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$depsMark = Join-Path $PSScriptRoot ".venv\.deps_ready"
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

if (-not (Test-Path $depsMark)) {
    Write-Host "[setup] Installing dependencies (first run only)..."
    & $venvPy -m pip install --upgrade pip
    & $venvPy -m pip install -r requirements.txt
    New-Item -ItemType File -Path $depsMark -Force | Out-Null
}

Write-Host "[run] Starting Streamlit..."
& $venvPy -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0
