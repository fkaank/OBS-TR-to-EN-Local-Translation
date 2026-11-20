@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing virtual environment. Follow README_CLIENT.md first.
  exit /b 1
)
".venv\Scripts\python.exe" -m streamtranslation.client %*
exit /b %ERRORLEVEL%
