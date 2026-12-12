@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Python 3.11 or newer is required.
    exit /b 1
  )
  python -m venv .venv
) else (
  py -3 -m venv .venv
)
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip install --force-reinstall --no-index --find-links "%~dp0wheels" lex-harness==0.1.3
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m lex_harness --version
