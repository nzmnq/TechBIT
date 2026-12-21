@echo off
REM Double-click or run from cmd.exe on Windows to record TechBIT USB logs.
setlocal
set "SCRIPT_DIR=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%record.ps1" %*
exit /b %ERRORLEVEL%
