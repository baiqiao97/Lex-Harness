@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run install.cmd first.
  exit /b 1
)
if not defined LEX_HOME set "LEX_HOME=%~dp0data"
".venv\Scripts\python.exe" -m lex_harness serve-mobile %*
