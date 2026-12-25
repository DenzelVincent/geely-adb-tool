@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found. Run:
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    exit /b 1
)

if not exist "vendor\platform-tools\adb.exe" (
    echo [ERROR] vendor\platform-tools\adb.exe not found.
    exit /b 1
)

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name GeelyAdbTool --icon "resources\app.ico" --add-data "vendor\platform-tools;vendor\platform-tools" --add-data "resources\app.ico;resources" --hidden-import winrt.windows.foundation --hidden-import winrt.windows.foundation.collections --hidden-import winrt.windows.networking.connectivity --hidden-import winrt.windows.networking.networkoperators main.py

if errorlevel 1 (
    echo [ERROR] Build failed
    exit /b 1
)
echo.
echo [OK] dist\GeelyAdbTool.exe
