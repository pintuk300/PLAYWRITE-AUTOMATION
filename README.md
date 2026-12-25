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

## Build Standalone `.exe` (Local)
```bat
build_exe.bat
```

## Auto-Build `.exe` on GitHub (Cloud Backup & Releases)
This repo includes [`.github/workflows/build-exe.yml`](.github/workflows/build-exe.yml) so you never lose the compiled `.exe`:

- **Automatic Release:** Push a version tag (e.g. `v4.0.0`):
  ```powershell
  git tag v4.0.0
  git push origin v4.0.0
  ```
  GitHub Actions builds `AutoFillPro-Universal.exe` on Windows and attaches it under **Releases**.
- **Manual Build:** Open the **Actions** tab on GitHub → **Build AutoFillPro Universal (.exe)** → **Run workflow** to build and download the `.exe` anytime.

