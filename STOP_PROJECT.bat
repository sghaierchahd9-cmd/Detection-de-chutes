@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop-this-project.ps1"
if errorlevel 1 (
  echo.
  echo L'arret a rencontre une erreur. Lis le message ci-dessus.
  pause >nul
  exit /b 1
)
echo.
echo Le projet est arrete.
pause >nul
