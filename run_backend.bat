@echo off
setlocal

cd /d "%~dp0backend"

if "%AMS_BACKEND_PORT%"=="" set "AMS_BACKEND_PORT=8010"
rem Auto-reload on code changes by default. Set AMS_BACKEND_RELOAD=0 to disable.
if "%AMS_BACKEND_RELOAD%"=="" set "AMS_BACKEND_RELOAD=1"

set UV_CACHE_DIR=%CD%\.uv-cache

echo Installing or updating backend dependencies with uv...
uv sync --dev
if errorlevel 1 (
    echo Backend dependency setup failed.
    exit /b 1
)

if exist ".venv\Scripts\python.exe" (
    set "BACKEND_PYTHON=.venv\Scripts\python.exe"
) else (
    set "BACKEND_PYTHON=python"
)

if /I "%AMS_BACKEND_RELOAD%"=="1" (
    echo Starting AI Ticket Analytics backend with reload at http://127.0.0.1:%AMS_BACKEND_PORT%
    "%BACKEND_PYTHON%" -m uvicorn app.main:app --host 127.0.0.1 --port %AMS_BACKEND_PORT% --reload
) else (
    echo Starting AI Ticket Analytics backend at http://127.0.0.1:%AMS_BACKEND_PORT%
    "%BACKEND_PYTHON%" -m uvicorn app.main:app --host 127.0.0.1 --port %AMS_BACKEND_PORT%
)

endlocal
