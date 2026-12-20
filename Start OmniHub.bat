@echo off
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "windows_app\omnihub_win.py"
    exit /b 0
)

if exist ".venv\Scripts\python.exe" (
    start "" ".venv\Scripts\python.exe" "windows_app\omnihub_win.py"
    exit /b 0
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "windows_app\omnihub_win.py"
    exit /b 0
)

where python >nul 2>nul
if %errorlevel%==0 (
    start "" python "windows_app\omnihub_win.py"
    exit /b 0
)

echo [OmniHub] Python virtual environment (.venv) not found.
echo Please create .venv and install dependencies from windows_app\requirements-windows.txt.
pause
exit /b 1
