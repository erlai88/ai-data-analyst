@echo off
setlocal EnableExtensions

cd /d "%~dp0"

echo [launch] Starting AI Data Analyst Assistant...
start "" cmd /c start.bat

timeout /t 5 >nul
start "" "http://localhost:8501"

echo [done] If browser did not open, visit http://localhost:8501 manually.
endlocal
