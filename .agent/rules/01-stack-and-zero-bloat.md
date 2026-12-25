# Rule 01: Tech Stack, Thread-Safety & Strict Zero-Bloat Lock (v4)

## 1. Undisputed 2026+ Minimal Stack (Windows Standalone EXE — Dual Mode)
Build **AutoFillPro Universal** (Dual Mode: **AutoFill Mode** + **Smart Scraper Mode**) using ONLY:
- **Language & Runtime:** Python 3.12+ managed via `uv` (Astral's Rust package manager).
- **Runtime Dependencies (STRICT MAX 3 LIBRARIES):**
  1. `patchright` — Undetected drop-in Playwright fork (2026+ standard: patches CDP `Runtime.enable` & `navigator.webdriver` leaks, supports Closed Shadow Roots, exact Playwright API `from patchright.sync_api import sync_playwright`).
  2. `openpyxl` — Pure lightweight `.xlsx` read/write (Excel input + styled Excel export).
  3. `pywebview` — Native Windows WebView2 window for Dark Glassmorphism HTML/CSS/Vanilla-JS UI.
- **Build Tool (Dev-Only):** `pyinstaller` (packages into a standalone Windows `.exe` requiring zero Python/Node/Playwright on target PCs).
- **Python Stdlib ONLY for Everything Else:** `json`, `hashlib`, `queue`, `threading`, `ctypes`, `winsound`, `tempfile`, `shutil`, `atexit`, `time`, `pathlib`, `csv`.

## 2. Hard Bans (NEVER Install or Use)
- **NEVER** install `crawlee`, `scrapy`, `beautifulsoup4`, `bs4`, `lxml`, `pandas`, `numpy`, `scipy`, `selenium`, `puppeteer`, `electron`, `tkinter`, `PyQt5/6`, `PySide6`, `customtkinter`, `nodejs`, `npm`, `ts-node`, `pkg`, or `requests`.
- **NEVER** bundle the 350 MB Chromium binary inside the `.exe`. Launch Windows pre-installed browser using `launch_persistent_context(user_data_dir=ephemeral_temp_dir, channel="msedge", headless=False, no_viewport=True)` with automatic fallback to `channel="chrome"`. Never spoof User-Agent or custom headers (preserves clean browser fingerprint).

## 3. MANDATORY Single-Thread Browser Worker Architecture (Prevents Greenlet Crash)
- `patchright.sync_api` uses `greenlet` and is **strictly single-thread affine**. Calling browser methods directly from `pywebview` JS-bridge threads causes instant crashes.
- Implement `src/browser_worker.py` running ONE dedicated daemon thread owning the `sync_playwright()` instance, browser context, and active page.
- All UI commands (open URL, pick element, flash verify, autofill, scrape, close) dispatch through a thread-safe `queue.Queue()` command/response bridge into this single worker thread.

## 4. Clean Folder Architecture
```text
AutoFillPro-Universal/
├── pyproject.toml
├── build_exe.bat
├── src/
│   ├── main.py              # Entry point, pywebview window, JS-Python API bridge, atexit cleanup
│   ├── browser_worker.py    # Dedicated single-thread Patchright worker + Queue dispatcher
│   ├── data_engine.py       # Dynamic JSON & Excel reader/writer, atomic save, duplicate skip
│   ├── picker_script.py     # Injected visual mouse picker (AutoFill + Scraper + Esc-cancel + Flash)
│   ├── automation_engine.py # AutoFill runner (cascading dropdowns, 15m wait, overnight recovery, OTP/CAPTCHA)
│   ├── scraper_engine.py    # Universal Scraper (Table, List, Network JSON API Sniffer, Pagination, dedupe)
│   ├── system_utils.py      # Windows Keep-Awake (ctypes), Beep alert (winsound), zero-trace wipe
│   └── ui/
│       ├── index.html       # Dark Glassmorphism Dual-Mode Dashboard
│       ├── styles.css       # Responsive styling, KPI cards, preview table, progress bar
│       └── app.js           # Clean ES6 vanilla JS bridge + 30-step Undo/Redo history stack
└── dist/                    # Final standalone EXE output
```

