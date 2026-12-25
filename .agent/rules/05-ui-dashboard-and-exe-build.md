# Rule 05: Premium Dark Glassmorphism Dual-Mode UI & Standalone EXE Build

## 1. World-Class Non-Developer UI (`pywebview` + HTML/CSS/JS)
Design a sleek, executive-grade **Dark Glassmorphism** desktop app (`#0B1120` deep slate background, frosted glass cards `rgba(30, 41, 59, 0.72)` with crisp `1px solid rgba(148, 163, 184, 0.18)` borders, electric cyan `#38BDF8` & emerald `#10B981` accents, clean sans-serif typography, `tabular-nums` on all counters).

### Top Global Header
- Brand title **AutoFillPro Universal** + 2-mode pill switcher: **`AutoFill Mode`** | **`Smart Scraper Mode`** + global **`New Job / Reset All`** button.

### Mode A: AutoFill Workflow (3 Clean Tabs)
- **Step 1 — Setup:** Drag-and-drop / Browse JSON or Excel with instant **Remove (`X`)** & **Replace File** + Sheet selector + Target URL + **Open Browser** / **Change URL & Reset Session** + Total / Already Completed / Pending strip.
- **Step 2 — Visual Field Mapping:** Toolbar with **Undo (`Ctrl+Z`)**, **Redo (`Ctrl+Y`)**, **Clear All**, **Save/Load/Unload `.map.json`**. Field cards showing sample Row 1 value + **Pick / Re-Pick**, **Flash Verify (Eye)**, locator pill, action dropdown, **Clear (`X`)**. Dedicated slots for **Submit**, **Next/Reset (Optional)**, **Success Indicator**.
- **Step 3 — Live Execution Dashboard:**
  - **4 Prominent Live KPI Cards (`tabular-nums`):** **Total Count** | **Completed Count** (Emerald glow) | **Remaining Count** (Amber) | **Time Remaining / ETA** (Cyan).
  - Animated Progress Bar (`0.0%–100%`), current row, speed (`rows/min`), Live Status Pill (`READY` | `RUNNING` | `SLOW SERVER WAIT` | `AUTO-RECOVERING` | `PAUSED: OTP/CAPTCHA` | `COMPLETED`).
  - Controls: `Test 1 Row`, `Start All`, `Pause / Resume`, `Stop`, `Unmark Last Row`, Speed Mode, Max Server Wait (1–15 min) + compact in-RAM Live Activity Log.

### Mode B: Smart Scraper Workflow (3 Clean Tabs)
- **Step 1 — Source & Output:** Target URL + **Open Browser** / **Change URL** + Output Format (`.json` or `.xlsx`) & Output File Path (with **Clear/Change** button).
- **Step 2 — Visual Data Selection:** Toolbar with **Undo (`Ctrl+Z`)**, **Redo (`Ctrl+Y`)**, **1-Click Grab Table**, **API JSON Sniffer**, **Add Column**, **Clear All**, **Save/Load/Unload `.scrape.json`**. Column cards with editable name, extract type (`Text`/`Link`/`Image`), **Pick / Re-Pick**, **Flash Verify (Eye)**, live matched-count pill, **Clear (`X`)**. Pagination slot (`Single Page` / `Pick Next Button` / `Pick Load More` / `Infinite Scroll` + Max Pages).
- **Step 3 — Live Scraper Dashboard:**
  - **4 Prominent Live KPI Cards (`tabular-nums`):** **Pages Scraped** | **Rows Extracted** (Emerald glow) | **Duplicates Skipped** (Amber) | **Elapsed / Speed** (Cyan).
  - Controls: `Test Page 1`, `Start Scraping`, `Pause / Resume`, `Stop` + compact **Live Data Preview Table** (last 10 rows) + post-finish **`Send Scraped File to AutoFill ->`** button.

## 2. Zero-Install Standalone `.exe` Packaging (`build_exe.bat`)
```bat
@echo off
uv sync
uv run pyinstaller --noconfirm --clean --windowed --onefile ^
  --name "AutoFillPro-Universal" ^
  --add-data "src/ui;ui" ^
  --collect-all patchright ^
  --hidden-import patchright.sync_api ^
  --hidden-import openpyxl ^
  --hidden-import webview ^
  src/main.py
```
- Always resolve `ui/` path via `getattr(sys, "_MEIPASS", Path(__file__).parent)`.
- **Verification Gate Before Done:**
  1. Run `uv run python src/main.py` and verify BOTH modes open cleanly with zero thread/greenlet or console errors.
  2. Smoke-test AutoFill (JSON/Excel load/remove, cascading select, Undo/Esc/Flash Verify, duplicate skip, 1-row fill) AND Smart Scraper (Table Grab, List Pick, API JSON Sniffer, pagination, `.json`/`.xlsx` atomic export, Send-to-AutoFill bridge).
  3. Run `build_exe.bat` and verify `dist/AutoFillPro-Universal.exe` launches cleanly standalone on Windows with Edge/Chrome.

