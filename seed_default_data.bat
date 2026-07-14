@echo off
setlocal

cd /d "%~dp0backend"
set UV_CACHE_DIR=%CD%\.uv-cache

echo Seeding default client and project...
uv run python -m app.db.seed

endlocal
