@echo off
REM Full verification: unit + API tests, then headless DOM checks if Node is present.
setlocal
cd /d "%~dp0"

echo ==============================================
echo  Scan2Go test suite
echo ==============================================
echo.

echo [1/4] Offers and totals engine
.venv\Scripts\python.exe -m pytest tests\test_pricing.py -q || goto :fail

echo.
echo [2/4] API end to end
.venv\Scripts\python.exe -m pytest tests\test_api.py -q || goto :fail

echo.
echo [3/4] Full end-to-end script (in-process)
.venv\Scripts\python.exe tests\smoke_e2e.py || goto :fail

echo.
echo [4/4] Frontend DOM smoke test
where node >nul 2>nul
if errorlevel 1 (
  echo      node not found - skipping the DOM smoke test.
) else (
  echo      install jsdom once:  npm install jsdom
  node tests\dom_smoke.js web || goto :fail
)

echo.
echo ==============================================
echo  ALL TESTS PASSED
echo ==============================================
goto :eof

:fail
echo.
echo TESTS FAILED - see the output above.
exit /b 1