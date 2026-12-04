@echo off
setlocal
cd /d "%~dp0"
if exist "sitedoctor.exe" (
  "%~dp0sitedoctor.exe"
) else (
  where py >nul 2>&1
  if errorlevel 1 (python sitedoctor.py) else (py -3 sitedoctor.py)
)
set "result=%errorlevel%"
pause
exit /b %result%
