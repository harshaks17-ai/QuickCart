@echo off
REM ---------------------------------------------------------------
REM Start QuickCart / Scan2Go over HTTPS on the local network.
REM
REM HTTPS matters on a phone: browsers only grant camera access to
REM secure origins, so over plain http the scanner is dead on arrival.
REM The certificate is issued by mkcert's local CA, which is already
REM trusted on this machine - but see run_mobile.bat for phones.
REM ---------------------------------------------------------------
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment missing. Run run.bat once first.
  exit /b 1
)

if not exist "certs\localhost.pem" (
  echo [1/2] No certificate found. Generating one with mkcert...
  where mkcert >nul 2>&1 || (
    echo   mkcert is not installed. Run: winget install FiloSottile.mkcert
    exit /b 1
  )
  mkcert -install >nul 2>&1
  mkcert -cert-file certs\localhost.pem -key-file certs\localhost-key.pem localhost 127.0.0.1 %2
  if errorlevel 1 exit /b 1
)

set SSL_CERT_FILE=%CD%\certs\localhost.pem
set SSL_KEY_FILE=%CD%\certs\localhost-key.pem

echo [2/2] Starting HTTPS on port 8000
echo       on this PC : https://localhost:8000
echo       on a phone: https://%IP% 8000>  -- see the note below
echo.
echo       The phone must trust the same certificate. If Chrome warns,
echo       install the CA on the phone, or use a tunnel (see run_mobile.bat).
echo.
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --ssl-keyfile "%SSL_KEY_FILE%" --ssl-certfile "%SSL_CERT_FILE%"
goto :eof