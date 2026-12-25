# Rule 04: World-Winner Smart Universal Scraper Mode (Zero Extra Libraries)

## 1. Three 100%-Accuracy Extraction Engines (`scraper_engine.py`)
Extract **any user-desired data** from **any website** (login-protected portals, React/Angular SPAs, HTML tables, card grids, iframes, Closed Shadow Roots) using Patchright's native DOM + Network engine — **0 extra scraping libraries**.

1. **1-Click Whole Table Grab:** Click anywhere inside an HTML `<table>` to auto-extract all headers + rows via `page.evaluate()` in < 5ms. User can uncheck unwanted columns before exporting.
2. **Smart Repeating List / Card Detector:** User adds custom column names (`Name`, `PlotNo`, `Status`, `Link`) and clicks **Pick**. Clicking 1 item (or 2 sibling items) auto-detects the repeating container selector and highlights **all matching items** in emerald green with a live count pill (e.g., `"25 items matched"`). Extracts `Inner Text`, `Link URL (href)`, `Image URL (src)`, or custom attribute.
3. **1-Click Network JSON API Sniffer (`page.on("response")`):** Passively listen to background `XHR/Fetch` `application/json` responses while browsing the page (in RAM only, last 20 payloads). Let user inspect detected JSON array endpoints (showing URL + record count) and extract the 100% clean structured API data directly to `.json`/`.xlsx` — zero broken CSS selectors on modern SPA portals!

## 2. Universal Pagination & Infinite Scroll Engine
User selects optional pagination mode (with Flash Verify + Undo + Clear `X`):
- **Next Page Button:** Click user-picked `Next` button -> wait patiently (1–15 min slow server rule) until page DOM hash / API payload changes -> extract next page -> auto-stop when `Next` is disabled/missing or DOM hash repeats.
- **Load More Button:** Click user-picked `Load More` button repeatedly until item count stops growing.
- **Infinite Scroll:** Smoothly scroll to bottom and wait for new items until height/count stabilizes.
- **Optional Cap:** Leave **Max Pages = Unlimited** or set an exact page/row limit.

## 3. Crash-Safe Checkpointing, Deduplication & Portal-to-Portal Bridge
- **SHA-256 Deduplication:** Hash each normalized row (`hashlib.sha256`) to auto-skip duplicate entries across overlapping pages and show exact `Duplicates Skipped` count.
- **Crash-Safe Atomic Save:** Immediately after EVERY scraped page, atomically write (`os.replace`) progress to `.json` or clean styled `.xlsx` (`openpyxl` bold frozen header + auto-column widths).
- **Direct AutoFill Bridge:** 1-click **"Send Scraped File to AutoFill ->"** button after scraping so Website A data flows directly into Website B AutoFill.
- **Reusable Recipe (`.scrape.json`):** Save selectors + column names + pagination config ONLY (zero scraped data).

