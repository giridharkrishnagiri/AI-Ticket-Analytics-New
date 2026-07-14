@echo off
setlocal

cd /d "%~dp0frontend"

if "%AMS_BACKEND_PORT%"=="" set "AMS_BACKEND_PORT=8010"
if "%VITE_API_BASE_URL%"=="" set "VITE_API_BASE_URL=http://127.0.0.1:%AMS_BACKEND_PORT%/api"

if not exist node_modules (
    echo Installing frontend dependencies with npm...
    npm.cmd install
    if errorlevel 1 (
        echo Frontend dependency setup failed.
        exit /b 1
    )
)

echo Frontend API base URL: %VITE_API_BASE_URL%
echo Starting AI Ticket Analytics frontend at http://127.0.0.1:5180
npm.cmd run dev

endlocal
