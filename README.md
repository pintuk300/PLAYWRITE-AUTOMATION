# PLAYWRITE-AUTOMATION

Dual-Mode AutoFill & Smart Universal Scraper Desktop App (**AutoFillPro Universal v4**) built with **Patchright**, **WebView2 (`pywebview`)**, and **openpyxl**.

## Tech Stack
- **Python 3.12+** (`uv` package manager)
- **Patchright** (`patchright>=1.50.0`)
- **OpenPyXL** (`openpyxl>=3.1.5`)
- **PyWebView** (`pywebview>=5.3`)
- **UI**: HTML, CSS, JavaScript (`src/ui/`)
- **Build (dev)**: PyInstaller (`pyinstaller>=6.11.0`)

## Setup & Run
```bash
uv sync
uv run python src/main.py
```

## Build Standalone `.exe`
```bat
build_exe.bat
```
