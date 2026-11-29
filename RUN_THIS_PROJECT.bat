@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run-this-project.ps1"
if errorlevel 1 (
  echo.
  echo Le demarrage a echoue. Lis le message ci-dessus, puis appuie sur une touche.
  pause >nul
  exit /b 1
)
echo.
echo Le projet est demarre. Appuie sur une touche pour fermer cette fenetre.
pause >nul
