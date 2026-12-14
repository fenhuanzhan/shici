@echo off
setlocal
set "APP_DIR=%~dp0"
cd /d "%APP_DIR%"

if exist "%APP_DIR%.venv\Scripts\pythonw.exe" (
    start "" "%APP_DIR%.venv\Scripts\pythonw.exe" "%APP_DIR%main.py"
    exit /b 0
)

set "UV_BIN=%USERPROFILE%\.local\bin\uv.exe"
if not exist "%UV_BIN%" (
    for /f "delims=" %%I in ('where uv 2^>nul') do if not defined UV_FOUND set "UV_BIN=%%I" & set "UV_FOUND=1"
)
if exist "%UV_BIN%" (
    powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -WindowStyle Hidden -FilePath $env:UV_BIN -ArgumentList @('run','--with-requirements','requirements.txt','pythonw','main.py')"
    exit /b 0
)

python -c "import PySide6" >nul 2>&1
if %errorlevel% equ 0 (
    start "" pythonw "%APP_DIR%main.py"
    exit /b 0
)

echo [Shici] PySide6 runtime not found. Please install uv or project dependencies.
pause
exit /b 1
