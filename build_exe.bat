@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "UV_CMD=uv"
where uv >nul 2>nul
if errorlevel 1 (
    if exist "%USERPROFILE%\.local\bin\uv.exe" (
        set "UV_CMD=%USERPROFILE%\.local\bin\uv.exe"
    ) else (
        echo [ERROR] uv not found. Please install uv first.
        exit /b 1
    )
)

echo [1/2] Syncing dependencies with uv...
"%UV_CMD%" sync
if errorlevel 1 (
    echo [ERROR] uv sync failed.
    exit /b 1
)

echo [2/2] Building standalone AutoFillPro-Universal.exe...
"%UV_CMD%" run pyinstaller --noconfirm --clean --windowed --onefile ^
  --name "AutoFillPro-Universal" ^
  --add-data "src/ui;ui" ^
  --collect-all patchright ^
  --hidden-import patchright.sync_api ^
  --hidden-import openpyxl ^
  --hidden-import webview ^
  --hidden-import webview.platforms.edgechromium ^
  --hidden-import webview.platforms.winforms ^
  --hidden-import clr ^
  --paths src ^
  src/main.py

if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)

echo.
echo [DONE] Standalone executable created: dist\AutoFillPro-Universal.exe
exit /b 0
