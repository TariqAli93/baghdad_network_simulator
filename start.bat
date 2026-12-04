@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
title Baghdad Network Simulator
set "UV_PYTHON_DOWNLOADS=never"
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "PYLAUNCHER_ALLOW_INSTALL="
rem A double-click starts Vite dev mode in a developer checkout (.git present) and the built application in
rem the delivery archive (no .git; it ships frontend\dist), which needs neither Node.js nor pnpm.
rem Explicit launcher arguments always keep their existing meaning.
set "DEFAULT_MODE="
if "%~1"=="" if exist ".git" set "DEFAULT_MODE=--dev"

rem Prefer the existing environment; do not install anything during a ready launch.
if not exist ".venv\Scripts\python.exe" goto system_python
".venv\Scripts\python.exe" -c "import sys; raise SystemExit(sys.version_info[:2] != (3,13))" >nul 2>&1
if errorlevel 1 goto system_python
".venv\Scripts\python.exe" scripts\launcher.py %DEFAULT_MODE% %*
goto finish

:system_python
where py.exe >nul 2>&1
if errorlevel 1 goto path_python
py -3.13 -c "import sys; raise SystemExit(sys.version_info[:2] != (3,13))" >nul 2>&1
if errorlevel 1 goto path_python
py -3.13 scripts\launcher.py %DEFAULT_MODE% %*
goto finish

:path_python
rem Skip Windows Store execution aliases (they can open the Store unexpectedly).
for /f "delims=" %%P in ('where python.exe 2^>nul ^| findstr /v /i /l "WindowsApps"') do (
    "%%P" -c "import sys; raise SystemExit(sys.version_info[:2] != (3,13))" >nul 2>&1
    if not errorlevel 1 (
        "%%P" scripts\launcher.py %DEFAULT_MODE% %*
        goto finish
    )
)

:uv_bootstrap
where uv.exe >nul 2>&1
if not errorlevel 1 goto find_python
echo [MISSING] Python 3.13 bootstrap interpreter
echo [MISSING] uv package manager
if /i "%~1"=="--check" goto missing
if /i "%~1"=="--doctor" goto missing
where winget.exe >nul 2>&1
if errorlevel 1 goto manual
choice /c YN /n /m "Install uv using Windows Package Manager? [Y/N] "
if errorlevel 2 goto declined
if not errorlevel 1 goto declined
winget install --id astral-sh.uv --exact
if errorlevel 1 goto failed
set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Links;%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Microsoft\WindowsApps"
where uv.exe >nul 2>&1
if errorlevel 1 goto reopen

:find_python
uv python find 3.13 --no-python-downloads --offline >nul 2>&1
if not errorlevel 1 goto uv_run
echo [MISSING] Python 3.13
if /i "%~1"=="--check" goto missing
if /i "%~1"=="--doctor" goto missing
choice /c YN /n /m "Download Python 3.13 using uv? [Y/N] "
if errorlevel 2 goto declined
if not errorlevel 1 goto declined
set "UV_PYTHON_DOWNLOADS="
uv python install 3.13
if errorlevel 1 goto failed
set "UV_PYTHON_DOWNLOADS=never"
uv python find 3.13 --no-python-downloads --offline >nul 2>&1
if errorlevel 1 goto failed

:uv_run
uv run --isolated --no-project --python 3.13 --no-python-downloads --offline python scripts\launcher.py %DEFAULT_MODE% %*
goto finish

:manual
echo Install uv or Python 3.13 using the official installer, then reopen this file.
goto missing
:reopen
echo uv was installed but is not visible yet. Close and reopen the launcher.
goto missing
:declined
echo Installation declined. Application not started.
set "result=1"
goto end
:failed
echo Installation or verification failed. Application not started.
:missing
set "result=1"
goto end
:finish
set "result=%ERRORLEVEL%"
:end
if not "%result%"=="0" pause
exit /b %result%
