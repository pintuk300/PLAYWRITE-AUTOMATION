"""Smart Universal Scraper Engine: Table Grab, List/Card Detector, API JSON Sniffer & Pagination."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from browser_worker import BrowserWorker
from data_engine import atomic_write_json, atomic_write_xlsx, compute_row_hash
from system_utils import play_alert_chime, set_keep_awake

BACKOFF_SCHEDULE = (15, 30, 60, 120)


class ScraperEngine:
    """Zero-extra-library scraper engine executing inside BrowserWorker thread."""

    def __init__(self, worker: BrowserWorker, emit: Callable[[dict[str, Any]], None]) -> None:
        self._worker = worker
        self._emit = emit
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._running = False
        self.last_output_path: str = ""

    def is_running(self) -> bool:
        return self._running

    def request_stop(self) -> None:
        self._stop_event.set()
        self._pause_event.clear()

    def request_pause(self) -> None:
        self._pause_event.set()

    def request_resume(self) -> None:
        self._pause_event.clear()

    def _log(self, msg: str, level: str = "info") -> None:
        self._emit({"type": "log", "level": level, "message": msg})

    def _status(self, state: str, detail: str = "") -> None:
        self._emit({"type": "scraper_status", "state": state, "detail": detail})

    def _sleep_interruptible(self, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self._stop_event.is_set():
                return True
            time.sleep(0.2)
        return self._stop_event.is_set()

    def _wait_if_paused(self, auto_resume_otp: bool = False) -> bool:
        while self._pause_event.is_set() and not self._stop_event.is_set():
            if auto_resume_otp:
                try:
                    chk = self._worker.detect_otp_or_captcha()
                    if not chk.get("detected"):
                        self._pause_event.clear()
                        self._status("RUNNING", "Auto-resumed after OTP/CAPTCHA")
                        break
                except Exception:
                    pass
            time.sleep(0.4)
        return self._stop_event.is_set()

    def _check_otp_guard(self, auto_resume_otp: bool) -> bool:
        if self._stop_event.is_set():
            return True
        try:
            chk = self._worker.detect_otp_or_captcha()
            if chk.get("detected"):
                kind = chk.get("kind", "OTP/CAPTCHA")
                self._pause_event.set()
                self._worker.bring_to_front()
                play_alert_chime()
                self._status("PAUSED_OTP", f"{kind} Detected — Solve in Browser, then click Resume")
                self._log(f"{kind} detected during scraping. Paused.", "warn")
                return self._wait_if_paused(auto_resume_otp=auto_resume_otp)
        except Exception:
            pass
        return self._stop_event.is_set()

    def _wait_for_server_recovery(self, target_url: str, timeout_ms: int) -> bool:
        attempt = 0
        while not self._stop_event.is_set():
            wait_s = BACKOFF_SCHEDULE[min(attempt, len(BACKOFF_SCHEDULE) - 1)]
            attempt += 1
            self._status("AUTO_RECOVERING", f"Server down — retrying in {wait_s}s (#{attempt})")
            if self._sleep_interruptible(wait_s):
                return False
            try:
                page = self._worker.get_page()
                if target_url:
                    page.goto(target_url, wait_until="domcontentloaded", timeout=min(timeout_ms, 90_000))
                else:
                    page.reload(wait_until="domcontentloaded", timeout=min(timeout_ms, 90_000))
                is_err, _ = self._worker.is_server_error_page()
                if not is_err:
                    self._status("RUNNING", "Server recovered — continuing scrape")
                    return True
            except Exception as exc:
                self._log(f"Recovery attempt #{attempt} failed: {exc}", "warn")
        return False

    def _save_atomic(self, output_path: Path, fmt: str, headers: list[str], rows: list[dict[str, Any]]) -> None:
        if fmt == "xlsx":
            atomic_write_xlsx(output_path, headers, rows, sheet_name="ScrapedData")
        else:
            atomic_write_json(output_path, rows)

    def _extract_current(self, mode: str, config: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
        if mode == "table":
            table_selector = str(config.get("table_selector", "")).strip()
            selected_cols = config.get("selected_table_columns") or []
            res = self._worker.extract_table(table_selector)
            headers = list(res.get("headers", []))
            rows = list(res.get("rows", []))
            if selected_cols:
                keep = [h for h in headers if h in selected_cols]
                if keep:
                    headers = keep
                    rows = [{k: r.get(k, "") for k in headers} for r in rows]
            return headers, rows

        if mode == "api":
            api_id = int(config.get("api_id", 0))
            payload = self._worker.get_sniffed_payload(api_id)
            if not payload:
                raise ValueError("Selected API payload is no longer in buffer. Reload page and sniff again.")
            headers = list(payload.get("headers", []))
            rows = list(payload.get("rows", []))
            selected_cols = config.get("selected_api_columns") or []
            if selected_cols:
                keep = [h for h in headers if h in selected_cols]
                if keep:
                    headers = keep
                    rows = [{k: r.get(k, "") for k in headers} for r in rows]
            return headers, rows

        # Repeating list / card mode
        columns = [c for c in config.get("columns", []) if c.get("selector") and c.get("name")]
        if not columns:
            raise ValueError("Add and pick at least one column (or use 1-Click Grab Table / API Sniffer).")
        res = self._worker.extract_list(columns)
        return list(res.get("headers", [])), list(res.get("rows", []))

    def run(self, config: dict[str, Any], test_one_page: bool = False) -> None:
        self._stop_event.clear()
        self._pause_event.clear()
        self._running = True
        set_keep_awake(True)

        scrape_mode = str(config.get("scrape_mode", "list")).lower()  # "list" | "table" | "api"
        pagination_mode = str(config.get("pagination_mode", "single")).lower()  # single | next | load_more | scroll
        next_selector = str(config.get("next_selector", "")).strip()
        load_more_selector = str(config.get("load_more_selector", "")).strip()
        max_pages = int(config.get("max_pages") or 0)  # 0 = unlimited
        output_format = "xlsx" if str(config.get("output_format", "xlsx")).lower() == "xlsx" else "json"
        output_path_str = str(config.get("output_path", "")).strip()
        target_url = str(config.get("target_url", "")).strip()
        timeout_ms = max(60_000, min(900_000, int(config.get("timeout_ms", 600_000))))
        auto_resume_otp = bool(config.get("auto_resume_otp", True))
        pacing = str(config.get("pacing", "normal")).lower()

        if not output_path_str:
            ext = ".xlsx" if output_format == "xlsx" else ".json"
            output_path = Path.cwd() / f"scraped_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
        else:
            output_path = Path(output_path_str)
            if output_path.suffix.lower() not in (".json", ".xlsx"):
                output_path = output_path.with_suffix(".xlsx" if output_format == "xlsx" else ".json")
            output_format = "xlsx" if output_path.suffix.lower() == ".xlsx" else "json"

        all_headers: list[str] = []
        all_rows: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()
        pages_scraped = 0
        duplicates_skipped = 0
        start_ts = time.monotonic()

        try:
            if not self._worker.has_open_page():
                self._worker.open_browser(url=target_url, timeout_ms=timeout_ms)

            self._status("RUNNING", "Test Page 1" if test_one_page else "Scraping started")
            self._log(f"Scraper started ({scrape_mode} mode, pagination={pagination_mode}) -> {output_path.name}", "info")

            prev_sig = ""
            while not self._stop_event.is_set():
                if self._wait_if_paused(auto_resume_otp=auto_resume_otp):
                    break
                if self._check_otp_guard(auto_resume_otp=auto_resume_otp):
                    break

                is_err, reason = self._worker.is_server_error_page()
                if is_err:
                    self._log(f"Scraper server issue: {reason}", "warn")
                    if not self._wait_for_server_recovery(target_url, timeout_ms):
                        break
                    continue

                headers, raw_rows = self._extract_current(scrape_mode, config)
                for h in headers:
                    if h not in all_headers:
                        all_headers.append(h)

                new_in_page = 0
                for r in raw_rows:
                    rh = compute_row_hash(r, exclude_keys=set())
                    if rh in seen_hashes:
                        duplicates_skipped += 1
                        continue
                    seen_hashes.add(rh)
                    all_rows.append(r)
                    new_in_page += 1

                pages_scraped += 1
                self._save_atomic(output_path, output_format, all_headers, all_rows)
                self.last_output_path = str(output_path)

                elapsed = max(0.001, time.monotonic() - start_ts)
                self._emit({
                    "type": "scraper_progress",
                    "pages": pages_scraped,
                    "rows": len(all_rows),
                    "duplicates": duplicates_skipped,
                    "elapsed_sec": int(elapsed),
                    "rps": round(len(all_rows) / elapsed, 2),
                    "output_path": str(output_path),
                    "headers": all_headers,
                    "preview": all_rows[-10:],
                })
                self._log(
                    f"Page {pages_scraped}: +{new_in_page} new rows ({duplicates_skipped} dupes skipped). Saved atomically.",
                    "success",
                )

                if test_one_page or scrape_mode == "api" or pagination_mode == "single":
                    break
                if max_pages > 0 and pages_scraped >= max_pages:
                    self._log(f"Reached Max Pages limit ({max_pages}).", "info")
                    break

                page = self._worker.get_page()
                cur_sig = self._worker.get_dom_signature().get("sig", "")

                if pagination_mode == "next":
                    if not next_selector:
                        break
                    loc = self._worker.resolve_locator(page, next_selector).first
                    if loc.count() == 0:
                        self._log("Next button not found — pagination complete.", "info")
                        break
                    try:
                        disabled = loc.is_disabled() or (loc.get_attribute("aria-disabled") == "true")
                        cls = (loc.get_attribute("class") or "").lower()
                        if disabled or "disabled" in cls.split():
                            self._log("Next button disabled — pagination complete.", "info")
                            break
                    except Exception:
                        pass
                    loc.scroll_into_view_if_needed(timeout=10_000)
                    loc.click(timeout=timeout_ms)
                    # Wait patiently for DOM hash change (slow server rule)
                    wait_start = time.monotonic()
                    changed = False
                    while not self._stop_event.is_set():
                        time.sleep(0.45)
                        if self._check_otp_guard(auto_resume_otp=auto_resume_otp):
                            break
                        new_sig = self._worker.get_dom_signature().get("sig", "")
                        if new_sig and new_sig != cur_sig:
                            changed = True
                            break
                        if (time.monotonic() - wait_start) * 1000 >= min(timeout_ms, 120_000):
                            break
                    if not changed or new_sig == prev_sig:
                        self._log("Page content did not change — ending pagination.", "info")
                        break
                    prev_sig = cur_sig

                elif pagination_mode == "load_more":
                    if not load_more_selector:
                        break
                    before_count = len(raw_rows)
                    loc = self._worker.resolve_locator(page, load_more_selector).first
                    if loc.count() == 0 or not loc.is_visible():
                        self._log("Load More button gone — complete.", "info")
                        break
                    loc.scroll_into_view_if_needed(timeout=10_000)
                    loc.click(timeout=timeout_ms)
                    wait_start = time.monotonic()
                    grew = False
                    while not self._stop_event.is_set():
                        time.sleep(0.5)
                        _, check_rows = self._extract_current(scrape_mode, config)
                        if len(check_rows) > before_count:
                            grew = True
                            break
                        if (time.monotonic() - wait_start) > 25:
                            break
                    if not grew:
                        self._log("No new items loaded — ending Load More loop.", "info")
                        break

                elif pagination_mode == "scroll":
                    before_h = page.evaluate("() => document.body.scrollHeight")
                    page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
                    if self._sleep_interruptible(2.0 if pacing == "human" else 1.2):
                        break
                    after_h = page.evaluate("() => document.body.scrollHeight")
                    if after_h <= before_h and new_in_page == 0:
                        self._log("Reached bottom of infinite scroll.", "info")
                        break

                if pacing == "human":
                    if self._sleep_interruptible(1.0):
                        break

            if self._stop_event.is_set():
                self._status("STOPPED", "Stopped by user (partial data saved)")
            else:
                self._status("COMPLETED", f"Saved {len(all_rows)} rows to {output_path.name}")
        except Exception as exc:
            self._status("ERROR", str(exc)[:120])
            self._log(f"Scraper error: {exc}", "error")
        finally:
            self._running = False
            set_keep_awake(False)
            self._emit({
                "type": "scraper_done",
                "output_path": str(output_path) if all_rows else self.last_output_path,
                "rows": len(all_rows),
                "pages": pages_scraped,
                "duplicates": duplicates_skipped,
                "headers": all_headers,
                "preview": all_rows[-10:],
            })
