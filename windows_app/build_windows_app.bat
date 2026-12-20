@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

echo ============================================================
echo   OmniHub Windows Standalone Build Script (PyInstaller)
echo ============================================================

set "SCRIPT_DIR=%~dp0"
pushd "%SCRIPT_DIR%\.."
set "PROJECT_ROOT=%CD%"

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10-3.13 not found. Please install from https://www.python.org/downloads/ and check "Add Python to PATH".
    popd
    exit /b 1
)

set "VENV_DIR=%PROJECT_ROOT%\.venv_win"
if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo [1/4] Creating isolated build virtualenv .venv_win ...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        popd
        exit /b 1
    )
)

echo [2/4] Installing / verifying desktop and packaging dependencies ...
"%VENV_DIR%\Scripts\python.exe" -m pip install --upgrade pip -q
"%VENV_DIR%\Scripts\python.exe" -m pip install -r "%PROJECT_ROOT%\windows_app\requirements-windows.txt"
if errorlevel 1 (
    echo [ERROR] Dependency installation failed. Please check your network connection.
    popd
    exit /b 1
)

echo [3/4] Generating multi-size AppIcon.ico ...
"%VENV_DIR%\Scripts\python.exe" "%PROJECT_ROOT%\windows_app\generate_icon.py"
if errorlevel 1 (
    echo [ERROR] Failed to generate application icon.
    popd
    exit /b 1
)

echo [4/4] Building standalone OmniHub.exe with PyInstaller ...
"%VENV_DIR%\Scripts\pyinstaller.exe" --noconfirm --clean ^
    --distpath "%PROJECT_ROOT%\dist" ^
    --workpath "%PROJECT_ROOT%\build\pyinstaller" ^
    "%PROJECT_ROOT%\windows_app\OmniHub.spec"
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    popd
    exit /b 1
)

set "ZIP_OUT=%PROJECT_ROOT%\OmniHub-Windows-x64.zip"
if exist "%ZIP_OUT%" del /f /q "%ZIP_OUT%"

echo Packaging portable archive OmniHub-Windows-x64.zip ...
"%VENV_DIR%\Scripts\python.exe" -m zipfile -c "%ZIP_OUT%" "%PROJECT_ROOT%\dist\OmniHub"
if errorlevel 1 (
    echo [ERROR] Failed to create release archive.
    popd
    exit /b 1
)

echo.
echo [DONE] Windows client build succeeded!
echo   - Executable: %PROJECT_ROOT%\dist\OmniHub\OmniHub.exe
echo   - Portable archive: %ZIP_OUT%
popd
endlocal
