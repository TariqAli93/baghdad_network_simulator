@echo off
rem Check this computer and the installation (PASS / WARN / FAIL). Changes nothing except a saved report.
title Baghdad Network Simulator - diagnostics
cd /d "%~dp0..\.." || exit /b 1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0doctor.ps1" -Save
set "result=%ERRORLEVEL%"
echo.
pause
exit /b %result%
