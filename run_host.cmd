@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing virtual environment. Follow README.md first.
  exit /b 1
)
".venv\Scripts\python.exe" -m streamtranslation.host %*
exit /b %ERRORLEVEL%
