@echo off
REM ---------------------------------------------------------------
REM Show the phone setup steps, with your current LAN address.
REM ---------------------------------------------------------------
setlocal
cd /d "%~dp0"

set IP=
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4 Address"') do (
  for /f "tokens=* delims= " %%b in ("%%a") do set IP=%%b
)

echo.
echo ============================================================
echo   Open this on your phone (same Wi-Fi)
echo ============================================================
echo.
echo     https://%IP%:8000
echo.
echo ============================================================
echo   ONE-TIME PHONE SETUP so the camera is allowed
echo ============================================================
echo.
echo  The certificate is signed by a local "mkcert" CA. Your PC
echo  trusts it, but the phone does not yet, so the browser will
echo  show a privacy warning. Install the CA once:
echo.
echo  ANDROID (Chrome / Edge):
echo    1. Copy certs\rootCA.pem to the phone
echo       (cable, Google Drive, or any file share)
echo    2. Settings ^> Security ^> More security settings
echo       ^> Encryption & credentials ^> Install a certificate
echo       ^> CA certificate
echo    3. Pick rootCA.pem, confirm the warning
echo    4. Reopen https://%IP%:8000 - the warning disappears
echo.
echo  iPHONE (Safari):
echo    1. AirDrop / email / Files app the certs\rootCA.pem
echo    2. Settings ^> General ^> VPN & Device Management
echo       ^> tap the profile ^> Install
echo    3. Then Settings ^> General ^> About ^> Certificate
echo       Trust Settings ^> enable full trust for the mkcert CA
echo    4. Reopen https://%IP%:8000
echo.
echo  TIP: after the site loads, use Chrome menu ^> Add to Home
echo  screen to install it like an app.
echo.
echo  NOT WORKING? The camera needs a secure origin. If the
echo  warning persists the CA is not trusted yet - redo the
echo  steps above. Chrome caches the bad state, so close the
echo  tab and reopen it.
echo.
pause