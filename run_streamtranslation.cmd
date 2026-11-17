@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing .venv: first create the Python environment as described in README.md
  exit /b 1
)
".venv\Scripts\python.exe" -m streamtranslation.main %*
exit /b %ERRORLEVEL%
