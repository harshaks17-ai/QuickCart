@echo off
REM ---------------------------------------------------------------
REM Expose the local app on a public https URL via a Cloudflare
REM quick tunnel. Useful for testing on a phone over mobile data,
REM or sharing a link - no port forwarding and no router setup.
REM
REM The URL changes every run (it is a temporary trycloudflare
REM address) and the app is reachable by ANYONE who has it while
REM the tunnel is up. Kill it with Ctrl+C or see stop_tunnel.bat.
REM ---------------------------------------------------------------
setlocal
cd /d "%~dp0"

where cloudflared >nul 2>&1 || (
  echo cloudflared is not installed. Run:
  echo   winget install --id Cloudflare.cloudflared --exact
  exit /b 1
)

REM 1. local origin for the tunnel, bound to loopback only
echo [1/2] Starting local server on 127.0.0.1:8080 ...
start "QuickCart origin" /min .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8080
timeout /t 6 >nul

REM 2. the public tunnel
echo [2/2] Opening Cloudflare quick tunnel ...
echo.
echo     Your public link will appear below - copy it into your
echo     phone. It looks like https://something.trycloudflare.com
echo.
echo     Press Ctrl+C to shut the tunnel down.
echo.
cloudflared tunnel --url http://127.0.0.1:8080 --no-autoupdate
goto :eof