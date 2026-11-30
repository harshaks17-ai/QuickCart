@echo off
REM ---------------------------------------------------------------
REM Scan2Go local runner (Windows)
REM   1. creates .env on first run
REM   2. seeds demo data (MongoDB)
REM   3. starts the server on http://localhost:8000
REM ---------------------------------------------------------------
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating virtual environment...
  python -m venv .venv || goto :fail
)

if not exist ".env" (
  echo [2/3] Writing .env...
  .venv\Scripts\python.exe scripts\init_env.py || goto :fail
)

echo [3/3] Seeding data (MongoDB must be running)...
.venv\Scripts\python.exe -m app.seed || goto :fail
REM the shipped seed leaves the catalogue empty on purpose, so fill it here or
REM scanning finds nothing
.venv\Scripts\python.exe -m scripts.load_catalogue --apply || goto :fail

echo Starting Scan2Go on http://localhost:8000
echo       customer app  : http://localhost:8000/
echo       store console: http://localhost:8000/staff.html
echo       admin console: http://localhost:8000/admin.html
echo       test barcodes: http://localhost:8000/barcodes.html
echo.
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
goto :eof

:fail
echo.
echo Setup failed. See the error above.
exit /b 1