@echo off
setlocal EnableExtensions

cd /d "%~dp0"

set "PY311=C:\Users\86195\AppData\Local\Python\bin\python3.11.exe"
set "VENV_PY=.venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
  echo [setup] Creating virtual environment...
  if exist "%PY311%" (
    "%PY311%" -m venv .venv
  ) else (
    py -3.11 -m venv .venv
  )
)

if not exist "%VENV_PY%" (
  echo [error] Failed to create .venv. Please install Python 3.11 first.
  pause
  exit /b 1
)

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo [setup] Created .env from .env.example
)

echo [setup] Checking API dependencies...
"%VENV_PY%" -c "import fastapi, uvicorn, duckdb, pandas" >nul 2>&1
if errorlevel 1 (
  echo [setup] Installing requirements...
  "%VENV_PY%" -m pip install --upgrade pip
  if errorlevel 1 (
    echo [error] pip upgrade failed.
    pause
    exit /b 1
  )
  "%VENV_PY%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo [error] Dependency installation failed.
    pause
    exit /b 1
  )
)

echo [run] Starting API server at http://localhost:8000 ...
"%VENV_PY%" -m uvicorn api_server:app --host 0.0.0.0 --port 8000

endlocal
