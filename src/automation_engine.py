"""AutoFill Engine: cascading dropdowns, all input types, 15-min wait, overnight recovery & OTP guard."""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from patchright.sync_api import Page

from browser_worker import BrowserWorker
from data_engine import COMPLETED_VALUE, DataStore, normalize_date_for_input
from system_utils import play_alert_chime, set_keep_awake


BACKOFF_SCHEDULE = (15, 30, 60, 120)


class AutoFillEngine:
    """Runs inside BrowserWorker thread controlled via thread-safe Pause/Stop flags."""

    def __init__(self, worker: BrowserWorker, store: DataStore, emit: Callable[[dict[str, Any]], None]) -> None:
        self._worker = worker
        self._store = store
        self._emit = emit
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()  # set = paused
        self._running = False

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

    def _status(self, state: str, detail: str = "", extra: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"type": "autofill_status", "state": state, "detail": detail}
        if extra:
            payload.update(extra)
        self._emit(payload)

    def _issue(
        self,
        title: str,
        reason: str,
        fix_hint: str,
        kind: str = "general",
        column: str = "",
        slot: str = "",
        label: str = "",
        selector: str = "",
        severity: str = "error",
    ) -> None:
        """Emit an actionable, human-friendly diagnostic card to the UI."""
        self._emit({
            "type": "autofill_issue",
            "issue": {
                "title": title,
                "reason": reason,
                "fix_hint": fix_hint,
                "kind": kind,
                "column": column,
                "slot": slot,
                "label": label,
                "selector": selector,
                "severity": severity,
            },
        })

    def _clear_issue(self) -> None:
        self._emit({"type": "autofill_issue", "issue": None})

    def _pace_delay(self, pacing: str, is_keystroke: bool = False) -> None:
        if pacing in ("superfast", "fast"):
            return
        if pacing == "human":
            time.sleep(random.uniform(0.06, 0.16) if is_keystroke else random.uniform(0.28, 0.65))
            return
        # normal
        time.sleep(0.03 if is_keystroke else 0.15)

    def _adaptive_poll_sleep(self, elapsed_s: float, fast_mode: bool = True) -> float:
        """Fast polling right after submit/navigation, relaxing gently for slow servers."""
        if fast_mode:
            if elapsed_s < 1.5:
                return 0.03
            if elapsed_s < 6.0:
                return 0.09
            if elapsed_s < 15.0:
                return 0.18
            return 0.30
        if elapsed_s < 2.0:
            return 0.08
        return 0.25

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Sleep returning True if stop was requested."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self._stop_event.is_set():
                return True
            time.sleep(0.2)
        return self._stop_event.is_set()

    def _wait_if_paused(self, auto_resume_otp: bool = False) -> bool:
        """Block while paused. Returns True if stopped."""
        while self._pause_event.is_set() and not self._stop_event.is_set():
            if auto_resume_otp:
                try:
                    chk = self._worker.detect_otp_or_captcha()
                    if not chk.get("detected"):
                        self._log("OTP / CAPTCHA cleared — Auto-Resuming!", "success")
                        self._pause_event.clear()
                        self._status("RUNNING", "Auto-resumed after OTP/CAPTCHA")
                        break
                except Exception:
                    pass
            time.sleep(0.4)
        return self._stop_event.is_set()

    def _check_otp_guard(self, auto_resume_otp: bool) -> bool:
        """Return True if execution should stop, False to proceed."""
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
                self._log(f"{kind} detected ({chk.get('match')}). Paused for human verification.", "warn")
                return self._wait_if_paused(auto_resume_otp=auto_resume_otp)
        except Exception:
            pass
        return self._stop_event.is_set()

    def _wait_for_server_recovery(self, target_url: str, timeout_ms: int) -> bool:
        """Overnight zero-drop retry loop: 15s -> 30s -> 60s -> 120s repeating indefinitely."""
        attempt = 0
        while not self._stop_event.is_set():
            wait_s = BACKOFF_SCHEDULE[min(attempt, len(BACKOFF_SCHEDULE) - 1)]
            attempt += 1
            self._status("AUTO_RECOVERING", f"Server down — retrying in {wait_s}s (attempt #{attempt})")
            self._log(f"Server/network unavailable. Auto-recovering in {wait_s}s (attempt #{attempt})...", "warn")
            if self._sleep_interruptible(wait_s):
                return False
            try:
                if not self._worker.has_open_page():
                    self._worker.open_browser(url=target_url, timeout_ms=timeout_ms)
                else:
                    page = self._worker.get_page()
                    if target_url:
                        page.goto(target_url, wait_until="domcontentloaded", timeout=min(timeout_ms, 90_000))
                    else:
                        page.reload(wait_until="domcontentloaded", timeout=min(timeout_ms, 90_000))
                is_err, reason = self._worker.is_server_error_page()
                if not is_err:
                    self._log("Server recovered! Re-attempting current pending row.", "success")
                    self._status("RUNNING", "Server recovered — continuing")
                    return True
                self._log(f"Still recovering: {reason}", "warn")
            except Exception as exc:
                self._log(f"Recovery retry failed: {exc}", "warn")
        return False

    def _wait_for_element(
        self,
        page: Page,
        selector: str,
        timeout_ms: int,
        field_meta: dict[str, str] | None = None,
        fast_poll: bool = False,
    ):
        start = time.monotonic()
        announced_slow = False
        meta = field_meta or {}
        disp = meta.get("label") or meta.get("column") or selector[:40]
        while not self._stop_event.is_set():
            elapsed_s = time.monotonic() - start
            if elapsed_s * 1000 >= timeout_ms:
                diag = self._worker.diagnose_selector(page, selector)
                raise TimeoutError(f"Element '{disp}' not ready after {int(timeout_ms / 1000)}s. {diag}")
            try:
                vis = self._worker.find_visible_locator(page, selector)
                if vis is not None:
                    if announced_slow:
                        self._clear_issue()
                    return vis
            except Exception:
                pass
            if elapsed_s > 10.0 and not announced_slow:
                announced_slow = True
                diag = self._worker.diagnose_selector(page, selector)
                self._status("SLOW_SERVER_WAIT", f"Waiting for '{disp}' ({selector[:40]}) — Stop & Re-Pick if selector changed")
                self._issue(
                    title=f"Still waiting for \"{disp}\"",
                    reason=diag,
                    fix_hint="If the website is slow, keep waiting. If the page is already loaded, click Stop & Re-Pick this element.",
                    kind=meta.get("kind", "field"),
                    column=meta.get("column", ""),
                    slot=meta.get("slot", ""),
                    label=disp,
                    selector=selector,
                    severity="warn",
                )
            time.sleep(self._adaptive_poll_sleep(elapsed_s, fast_mode=fast_poll))
        raise InterruptedError("Stopped by user.")

    def _wait_for_form_ready(self, page: Page, first_mapping: dict[str, Any], timeout_ms: int) -> None:
        """Adaptively wait after Submit/Next until the form's full DOM & first input are ready & enabled."""
        selector = str(first_mapping.get("selector", "")).strip()
        if not selector:
            return
        start = time.monotonic()
        max_wait_ms = min(timeout_ms, 120_000)
        while not self._stop_event.is_set():
            elapsed_s = time.monotonic() - start
            if elapsed_s * 1000 >= max_wait_ms:
                return
            try:
                vis = self._worker.find_visible_locator(page, selector)
                if vis is not None:
                    ready = vis.evaluate(
                        "el => !el.disabled && !el.readOnly && (document.readyState === 'interactive' || document.readyState === 'complete')"
                    )
                    if ready:
                        return
            except Exception:
                pass
            time.sleep(self._adaptive_poll_sleep(elapsed_s, fast_mode=True))

    def _fill_select_cascading(self, page: Page, loc, value: str, timeout_ms: int, pacing: str) -> None:
        """Wait patiently for AJAX-populated <option> text/value; fallback to Select2 type-and-Enter."""
        val_str = str(value).strip()
        if not val_str:
            return
        tag = ""
        try:
            tag = (loc.evaluate("el => el.tagName.toLowerCase()") or "").strip()
        except Exception:
            pass

        if tag != "select":
            # Custom JS dropdown (Select2 / React Select / Combobox)
            loc.click(timeout=timeout_ms)
            self._pace_delay(pacing)
            page.keyboard.type(val_str, delay=35 if pacing == "human" else 0)
            self._pace_delay(pacing)
            page.keyboard.press("Enter")
            return

        start = time.monotonic()
        val_low = val_str.lower()
        while not self._stop_event.is_set():
            try:
                options = loc.evaluate(
                    "el => Array.from(el.options).map(o => ({v: String(o.value||''), t: String(o.text||'').trim()}))"
                )
                matched_val = None
                for opt in options:
                    if opt["v"].strip().lower() == val_low or opt["t"].lower() == val_low:
                        matched_val = opt["v"]
                        break
                if matched_val is None:
                    for opt in options:
                        if val_low and (val_low in opt["t"].lower()):
                            matched_val = opt["v"]
                            break
                if matched_val is not None:
                    loc.select_option(value=matched_val, timeout=10_000)
                    loc.evaluate(
                        "el => { el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); el.dispatchEvent(new Event('blur', {bubbles:true})); }"
                    )
                    return
            except Exception:
                pass
            if (time.monotonic() - start) * 1000 >= timeout_ms:
                raise TimeoutError(f"Dropdown option '{val_str}' did not load within timeout.")
            time.sleep(0.4)

    def _apply_field(self, page: Page, field: dict[str, Any], raw_value: Any, timeout_ms: int, pacing: str) -> None:
        selector = str(field.get("selector", "")).strip()
        if not selector:
            return
        col_name = str(field.get("column", "")).strip()
        action = str(field.get("action_type", "text")).lower()
        val = "" if raw_value is None else str(raw_value).strip()

        if action != "click" and val == "":
            return

        is_superfast = pacing == "superfast"
        loc = self._wait_for_element(
            page,
            selector,
            timeout_ms,
            field_meta={"kind": "field", "column": col_name, "label": col_name},
            fast_poll=(pacing in ("superfast", "fast")),
        )
        # In fast/superfast mode, Playwright fill/click auto-scrolls natively — skip extra IPC round-trip.
        if not is_superfast and pacing != "fast":
            try:
                loc.scroll_into_view_if_needed(timeout=10_000)
            except Exception:
                pass

        if action == "click":
            loc.click(timeout=timeout_ms)
        elif action == "select":
            self._fill_select_cascading(page, loc, val, timeout_ms, pacing)
        elif action == "checkbox":
            should_check = val.lower() in ("1", "true", "yes", "y", "checked", "on")
            if should_check:
                loc.check(timeout=timeout_ms)
            else:
                loc.uncheck(timeout=timeout_ms)
        elif action == "radio":
            loc.check(timeout=timeout_ms)
        elif action == "date":
            norm = normalize_date_for_input(val, "date")
            loc.fill(norm, timeout=timeout_ms)
            loc.evaluate(
                "el => { el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); el.dispatchEvent(new Event('blur', {bubbles:true})); }"
            )
        elif action == "file":
            p = Path(val)
            if p.exists():
                loc.set_input_files(str(p), timeout=timeout_ms)
            else:
                raise FileNotFoundError(f"Upload file not found: {val}")
        else:
            # text / textarea — loc.fill() focuses, clears, sets value & fires input/change in 1 fast IPC!
            if pacing == "human":
                loc.click(timeout=timeout_ms)
                loc.fill("", timeout=timeout_ms)
                for ch in val:
                    page.keyboard.insert_text(ch)
                    self._pace_delay(pacing, is_keystroke=True)
                loc.evaluate(
                    "el => { el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); el.dispatchEvent(new Event('blur', {bubbles:true})); }"
                )
            elif is_superfast:
                # Direct native fill + lightweight blur for React/Vue/Angular validation
                loc.fill(val, timeout=timeout_ms)
                loc.evaluate("el => el.dispatchEvent(new Event('blur', {bubbles:true}))")
            else:
                loc.fill(val, timeout=timeout_ms)
                loc.evaluate(
                    "el => { el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); el.dispatchEvent(new Event('blur', {bubbles:true})); }"
                )
        self._pace_delay(pacing)

    def _verify_submission(
        self,
        page: Page,
        before_sig: dict[str, Any],
        success_selector: str,
        timeout_ms: int,
        fast_poll: bool = True,
    ) -> bool:
        start = time.monotonic()
        max_wait_ms = min(timeout_ms, 90_000)
        while not self._stop_event.is_set():
            elapsed_s = time.monotonic() - start
            if success_selector:
                try:
                    if self._worker.find_visible_locator(page, success_selector) is not None:
                        return True
                except Exception:
                    pass
            else:
                try:
                    after = self._worker.get_dom_signature()
                    if after.get("url") != before_sig.get("url") or after.get("sig") != before_sig.get("sig"):
                        return True
                except Exception:
                    pass
            if elapsed_s * 1000 >= max_wait_ms:
                return False
            time.sleep(self._adaptive_poll_sleep(elapsed_s, fast_mode=fast_poll))
        return False

    def _maybe_save_debug_snapshot(self, enabled: bool, row_idx: int) -> None:
        if not enabled:
            return
        try:
            out_dir = Path.cwd() / "debug_snapshots"
            out_dir.mkdir(parents=True, exist_ok=True)
            ts = time.strftime("%Y%m%d_%H%M%S")
            path = out_dir / f"autofill_row_{row_idx + 1}_{ts}.png"
            self._worker.get_page().screenshot(path=str(path), full_page=False)
            self._log(f"Saved debug snapshot: {path.name}", "warn")
        except Exception:
            pass

    def run(self, config: dict[str, Any], test_one: bool = False) -> None:
        """Main AutoFill loop (executes on BrowserWorker thread)."""
        self._stop_event.clear()
        self._pause_event.clear()
        self._running = True
        set_keep_awake(True)

        mappings: list[dict[str, Any]] = [m for m in config.get("mappings", []) if m.get("selector")]
        raw_steps = config.get("wizard_steps") or []
        # Each item in wizard_steps represents an intermediate step (Step 1..K-1) with its Next button.
        # E.g. 3 Next buttons -> wizard_steps has 3 items, total_steps = 4 (Step 4 is Final Submit step).
        wizard_steps: list[dict[str, Any]] = raw_steps if isinstance(raw_steps, list) else []
        total_steps = len(wizard_steps) + 1
        save_mode = str(config.get("save_mode", "submit")).lower()
        if save_mode not in ("submit", "autosave"):
            save_mode = "submit"
        confirm_autosave = bool(config.get("confirm_autosave", False))
        submit_selector = str(config.get("submit_selector", "")).strip()
        next_selector = str(config.get("next_selector", "")).strip()
        success_selector = str(config.get("success_selector", "")).strip()
        target_url = str(config.get("target_url", "")).strip()
        timeout_ms = max(60_000, min(900_000, int(config.get("timeout_ms", 600_000))))
        pacing = str(config.get("pacing", "normal")).lower()
        auto_resume_otp = bool(config.get("auto_resume_otp", True))
        debug_snapshot = bool(config.get("debug_snapshot", False))
        max_auto_retries = max(0, min(5, int(config.get("max_auto_retries", 2))))
        skip_failed = bool(config.get("skip_failed", True))

        start_ts = time.monotonic()
        done_this_run = 0
        failed_this_run = 0
        self._clear_issue()

        try:
            if not mappings:
                self._issue(
                    title="No fields mapped yet",
                    reason="At least one column must be mapped to a webpage input before starting.",
                    fix_hint="Go to Step 2 and click Quick Pick or Pick next to a field.",
                    kind="mapping",
                    severity="error",
                )
                raise ValueError("No fields are mapped yet. Pick at least one field in Step 2.")

            summary = self._store.summary()
            if not summary["loaded"] or summary["total"] == 0:
                self._issue(
                    title="No data file loaded",
                    reason="Load a JSON or Excel file containing rows to fill.",
                    fix_hint="Go to Step 1 and click Browse Data File.",
                    kind="file",
                    severity="error",
                )
                raise ValueError("No data file loaded. Load a JSON or Excel file in Step 1.")

            # Pre-flight validate all intermediate wizard step Next buttons
            if wizard_steps:
                field_sel_map = {str(m.get("selector", "")).strip(): m.get("column", "") for m in mappings if m.get("selector")}
                for idx, ws in enumerate(wizard_steps):
                    step_num = idx + 1
                    ws_label = str(ws.get("label") or f"Step {step_num}").strip()
                    ws_sel = str(ws.get("next_selector") or "").strip()
                    if not ws_sel:
                        self._issue(
                            title=f"{ws_label} Next Button not picked",
                            reason=f"Your form has {total_steps} steps ({len(wizard_steps)} Next + Final Submit), but \"{ws_label}\" has no Next Button mapped.",
                            fix_hint=f"Click 'Pick {ws_label} Next' in Step 2 — or remove unused Next steps.",
                            kind="missing_step_next",
                            slot=f"step_next:{step_num}",
                            label=f"{ws_label} Next Button",
                            severity="warn",
                        )
                        self._status("READY", f"Pick Next Button for {ws_label} before starting")
                        self._log(f"Stopped before starting: '{ws_label}' Next Button is not picked.", "warn")
                        return
                    if ws_sel in field_sel_map:
                        dup_col = field_sel_map[ws_sel]
                        self._issue(
                            title=f"Wrong Next Button in {ws_label}",
                            reason=f"\"{ws_label}\" Next Button selector \"{ws_sel}\" is the same as input field \"{dup_col}\".",
                            fix_hint=f"Re-Pick the real Next button for {ws_label}.",
                            kind="invalid_step_next",
                            slot=f"step_next:{step_num}",
                            label=f"{ws_label} Next Button",
                            selector=ws_sel,
                            severity="error",
                        )
                        self._status("READY", f"Re-Pick {ws_label} Next Button (matches field '{dup_col}')")
                        self._log(f"Stopped before starting: '{ws_label}' Next Button matches input field '{dup_col}'.", "error")
                        return

            if save_mode == "submit" and not submit_selector:
                self._issue(
                    title="Submit Button not picked",
                    reason="Submit Button is ON, so you must pick the website's Submit button before starting.",
                    fix_hint="Click 'Pick Submit Button' — or turn Submit OFF (Auto-Save) inside the Submit Button card if this website saves automatically.",
                    kind="missing_submit",
                    slot="submit_selector",
                    label="Submit Button",
                    severity="warn",
                )
                self._status("READY", "Pick Submit Button first (or turn Submit OFF for Auto-Save sites)")
                self._log("Stopped before starting: Submit Button is ON but not picked.", "warn")
                return

            if save_mode == "submit" and submit_selector:
                dup_field = next((m.get("column", "") for m in mappings if str(m.get("selector", "")).strip() == submit_selector), "")
                if dup_field:
                    self._issue(
                        title=f"Wrong Submit Button (same as \"{dup_field}\")",
                        reason=f"Submit Button selector \"{submit_selector}\" is the exact same element as input field \"{dup_field}\".",
                        fix_hint="Click 'Re-Pick Submit Button' and select the actual Submit/Save button on the website.",
                        kind="invalid_submit",
                        slot="submit_selector",
                        label="Submit Button",
                        selector=submit_selector,
                        severity="error",
                    )
                    self._status("READY", f"Re-Pick Submit Button — currently same as '{dup_field}'")
                    self._log(f"Stopped before starting: Submit Button matches input field '{dup_field}' ({submit_selector}).", "error")
                    return

            if not self._worker.has_open_page():
                self._worker.open_browser(url=target_url, timeout_ms=timeout_ms)

            # Group mapped fields by step number (1..total_steps). Unassigned or out-of-range clamp safely.
            def _field_step(m: dict[str, Any]) -> int:
                try:
                    st = int(m.get("step", 1) or 1)
                except Exception:
                    st = 1
                return max(1, min(total_steps, st))

            step_buckets: dict[int, list[dict[str, Any]]] = {s: [] for s in range(1, total_steps + 1)}
            for m in mappings:
                step_buckets[_field_step(m)].append(m)
            # First input for post-submit form-ready wait (earliest step that has a field)
            first_form_mapping = next((step_buckets[s][0] for s in range(1, total_steps + 1) if step_buckets[s]), mappings[0])

            # Smart safety guard: if user turned Submit OFF (Auto-Save) but the live website
            # clearly HAS a visible Submit button, pause and warn BEFORE faking completion!
            # (Only check on single-step forms before starting; multi-step sites check submit on final step!)
            if save_mode == "autosave" and not confirm_autosave and not wizard_steps:
                detected = self._worker.detect_submit_button()
                if detected.get("found"):
                    btn_lbl = detected.get("label") or "Submit"
                    btn_tag = detected.get("tag") or "button"
                    self._issue(
                        title=f"Submit button found on this website (<{btn_tag}> {btn_lbl})",
                        reason=f"Submit Button is turned OFF (Auto-Save), but this webpage has a visible \"{btn_lbl}\" button.",
                        fix_hint="Click 'Pick Submit Button' to map it first — or click 'Run as Auto-Save Anyway' only if this site truly auto-saves without clicking Submit.",
                        kind="submit_detected",
                        slot="submit_selector",
                        label="Submit Button",
                        severity="warn",
                    )
                    self._status("READY", f"Warning: Website has a '{btn_lbl}' button — Pick Submit Button first")
                    self._log(f"Stopped safely: Submit is OFF, but visible button '{btn_lbl}' was detected on the page.", "warn")
                    return

            mode_label = "Auto-Save Mode" if save_mode == "autosave" else "Submit Mode"
            steps_note = f", {total_steps}-step wizard" if wizard_steps else ""
            self._status("RUNNING", f"{'Test 1 Row' if test_one else 'AutoFill'} started ({mode_label}{steps_note})")
            self._log(
                f"{'Test 1 Row' if test_one else 'AutoFill'} started ({mode_label}{steps_note}) — {summary['pending']} pending rows, timeout {int(timeout_ms / 1000)}s.",
                "info",
            )

            while not self._stop_event.is_set():
                if self._wait_if_paused(auto_resume_otp=auto_resume_otp):
                    break

                row_idx = self._store.next_pending_index(0)
                if row_idx is None:
                    final_s = self._store.summary()
                    if done_this_run == 0 and final_s["completed"] > 0 and final_s["failed"] == 0:
                        msg = f"All {final_s['total']} rows are already completed — nothing was re-entered."
                        self._status("COMPLETED", msg)
                        self._log(msg, "warn")
                    elif final_s["failed"] > 0:
                        msg = (
                            f"Finished remaining rows: {final_s['completed']} completed, "
                            f"{final_s['failed']} failed. Click 'Retry Failed ({final_s['failed']})' to retry only failed rows."
                        )
                        self._status("COMPLETED", msg)
                        self._log(msg, "warn")
                    else:
                        self._status("COMPLETED", "All rows completed successfully!")
                        self._log("100% of pending rows are completed!", "success")
                    break

                row = self._store.get_row(row_idx)
                row_label = f"Row {row_idx + 1}/{summary['total']}"
                self._emit_progress(start_ts, done_this_run, row_label)

                # Retry loop per row (auto-retry on flaky errors + overnight recovery on server down)
                row_success = False
                row_skipped_failed = False
                attempt_errors = 0
                last_ctx: dict[str, str] = {"kind": "general", "column": "", "slot": "", "label": "", "selector": ""}
                while not self._stop_event.is_set() and not row_success and not row_skipped_failed:
                    try:
                        if self._check_otp_guard(auto_resume_otp=auto_resume_otp):
                            break

                        is_err, reason = self._worker.is_server_error_page()
                        if is_err:
                            self._log(f"{row_label}: {reason}", "warn")
                            if not self._wait_for_server_recovery(target_url, timeout_ms):
                                break
                            continue

                        page = self._worker.get_page()
                        page.set_default_timeout(timeout_ms)

                        # Fill fields step-by-step (1-step flat form OR multi-step Next->Next->Submit wizard!)
                        is_fast_poll = pacing in ("superfast", "fast")
                        for step_num in range(1, total_steps + 1):
                            if self._stop_event.is_set():
                                break
                            cur_fields = step_buckets.get(step_num, [])
                            for m in cur_fields:
                                if self._stop_event.is_set():
                                    break
                                if self._wait_if_paused(auto_resume_otp=auto_resume_otp):
                                    break
                                col_name = m.get("column", "")
                                last_ctx = {
                                    "kind": "field",
                                    "column": col_name,
                                    "slot": "",
                                    "label": col_name,
                                    "selector": str(m.get("selector", "")),
                                }
                                raw_val = row.get(col_name, "")
                                self._apply_field(page, m, raw_val, timeout_ms, pacing)

                            if self._stop_event.is_set():
                                break

                            # Intermediate wizard step: click its Next button and adaptively wait for Step N+1!
                            if step_num < total_steps:
                                ws = wizard_steps[step_num - 1]
                                ws_label = str(ws.get("label") or f"Step {step_num}").strip()
                                ws_sel = str(ws.get("next_selector") or "").strip()
                                step_before_sig = self._worker.get_dom_signature()
                                last_ctx = {
                                    "kind": "slot",
                                    "column": "",
                                    "slot": f"step_next:{step_num}",
                                    "label": f"{ws_label} Next Button",
                                    "selector": ws_sel,
                                }
                                ws_loc = self._wait_for_element(
                                    page,
                                    ws_sel,
                                    timeout_ms,
                                    field_meta={"kind": "slot", "slot": f"step_next:{step_num}", "label": f"{ws_label} Next Button"},
                                    fast_poll=is_fast_poll,
                                )
                                if not is_fast_poll:
                                    ws_loc.scroll_into_view_if_needed(timeout=10_000)
                                ws_loc.click(timeout=timeout_ms)
                                self._pace_delay(pacing)

                                if self._check_otp_guard(auto_resume_otp=auto_resume_otp):
                                    break

                                # Adaptive wait until next step's first input (or Submit on final step) is ready & enabled
                                next_step_num = step_num + 1
                                next_fields = step_buckets.get(next_step_num, [])
                                if next_fields:
                                    self._wait_for_form_ready(page, next_fields[0], timeout_ms)
                                elif next_step_num == total_steps and save_mode == "submit" and submit_selector:
                                    self._wait_for_element(
                                        page,
                                        submit_selector,
                                        timeout_ms,
                                        field_meta={"kind": "slot", "slot": "submit_selector", "label": "Submit Button"},
                                        fast_poll=is_fast_poll,
                                    )
                                else:
                                    self._verify_submission(page, step_before_sig, "", min(timeout_ms, 30_000), fast_poll=is_fast_poll)

                        if self._stop_event.is_set():
                            break

                        if pacing not in ("superfast", "fast"):
                            if self._check_otp_guard(auto_resume_otp=auto_resume_otp):
                                break

                        before_sig = self._worker.get_dom_signature() if (save_mode == "submit" and not success_selector) else {}

                        if save_mode == "submit" and submit_selector:
                            last_ctx = {
                                "kind": "slot",
                                "column": "",
                                "slot": "submit_selector",
                                "label": "Submit Button",
                                "selector": submit_selector,
                            }
                            sub_loc = self._wait_for_element(
                                page,
                                submit_selector,
                                timeout_ms,
                                field_meta={"kind": "slot", "slot": "submit_selector", "label": "Submit Button"},
                                fast_poll=(pacing in ("superfast", "fast")),
                            )
                            if pacing not in ("superfast", "fast"):
                                sub_loc.scroll_into_view_if_needed(timeout=10_000)
                            sub_loc.click(timeout=timeout_ms)
                            self._pace_delay(pacing)

                            if self._check_otp_guard(auto_resume_otp=auto_resume_otp):
                                break

                            last_ctx = {
                                "kind": "verify",
                                "column": "",
                                "slot": "success_selector",
                                "label": "Success Indicator",
                                "selector": success_selector,
                            }
                            verified = self._verify_submission(
                                page,
                                before_sig,
                                success_selector,
                                timeout_ms,
                                fast_poll=(pacing in ("superfast", "fast")),
                            )
                            if not verified:
                                is_err2, reason2 = self._worker.is_server_error_page()
                                if is_err2:
                                    self._log(f"Post-submit error: {reason2}", "warn")
                                    if not self._wait_for_server_recovery(target_url, timeout_ms):
                                        break
                                    continue
                                raise TimeoutError(f"Submission verification did not confirm success for {row_label}.")
                        elif save_mode == "autosave":
                            if success_selector:
                                last_ctx = {
                                    "kind": "verify",
                                    "column": "",
                                    "slot": "success_selector",
                                    "label": "Success Indicator",
                                    "selector": success_selector,
                                }
                                ok_auto = self._verify_submission(
                                    page,
                                    before_sig,
                                    success_selector,
                                    min(timeout_ms, 30_000),
                                    fast_poll=(pacing in ("superfast", "fast")),
                                )
                                if not ok_auto:
                                    raise TimeoutError(f"Auto-Save indicator did not appear for {row_label}.")
                            else:
                                settle_s = 0.35 if pacing == "superfast" else (0.7 if pacing == "fast" else 1.2)
                                if self._sleep_interruptible(settle_s):
                                    break

                        # Atomic write-back ONLY after verified submission / auto-save settle
                        self._store.mark_row_status(row_idx, COMPLETED_VALUE)
                        done_this_run += 1
                        row_success = True
                        self._clear_issue()
                        self._log(f"{row_label} completed and saved atomically.", "success")
                        self._emit_progress(start_ts, done_this_run, row_label)

                        if next_selector and not test_one and not self._stop_event.is_set():
                            try:
                                next_loc = self._wait_for_element(
                                    page,
                                    next_selector,
                                    min(timeout_ms, 60_000),
                                    field_meta={"kind": "slot", "slot": "next_selector", "label": "Next / Reset Form"},
                                    fast_poll=(pacing in ("superfast", "fast")),
                                )
                                next_loc.click(timeout=min(timeout_ms, 60_000))
                                self._pace_delay(pacing)
                            except Exception as next_exc:
                                self._log(f"Next/Reset click warning: {next_exc}", "warn")
                                self._issue(
                                    title="Next / Reset Form button not clicked",
                                    reason=str(next_exc),
                                    fix_hint="Re-Pick the Next / Reset button in Step 2 (or clear it if the form resets automatically).",
                                    kind="slot",
                                    slot="next_selector",
                                    label="Next / Reset Form",
                                    selector=next_selector,
                                    severity="warn",
                                )

                        # Adaptive post-submit wait: only move into the next row's superfast fill
                        # once the full form's first input field is visible, enabled & ready!
                        if not test_one and not self._stop_event.is_set() and self._store.next_pending_index(0) is not None:
                            self._wait_for_form_ready(page, first_form_mapping, timeout_ms)

                    except InterruptedError:
                        break
                    except Exception as exc:
                        err_text = str(exc)
                        self._log(f"{row_label} error: {err_text}", "error")
                        self._maybe_save_debug_snapshot(debug_snapshot, row_idx)

                        # Build actionable fix hint for the exact broken field/slot
                        ctx_label = last_ctx.get("label") or "element"
                        if last_ctx.get("kind") == "verify":
                            fix_msg = "Check the website for a required field validation error, or pick a Success Indicator in Step 2."
                            title_msg = f"Save not confirmed ({row_label})"
                        elif last_ctx.get("slot") == "submit_selector":
                            fix_msg = "Re-Pick the Submit Button in Step 2 — or switch to Auto-Save mode if this site has no Submit button."
                            title_msg = f"Submit Button issue ({row_label})"
                        elif "dropdown option" in err_text.lower():
                            fix_msg = f"Check the Excel/JSON value for '{ctx_label}' or verify the dropdown selector with Flash Verify."
                            title_msg = f"Dropdown value missing in \"{ctx_label}\""
                        else:
                            fix_msg = f"Click 'Re-Pick {ctx_label}' to update this selector, or check it with Flash Verify."
                            title_msg = f"Failed at \"{ctx_label}\" ({row_label})"

                        self._issue(
                            title=title_msg,
                            reason=err_text,
                            fix_hint=fix_msg,
                            kind=last_ctx.get("kind", "general"),
                            column=last_ctx.get("column", ""),
                            slot=last_ctx.get("slot", ""),
                            label=ctx_label,
                            selector=last_ctx.get("selector", ""),
                            severity="error",
                        )
                        is_err, _ = self._worker.is_server_error_page()
                        if is_err or any(
                            k in err_text.lower()
                            for k in ("net::", "connection", "target closed", "502", "503", "504", "500", "err_name_not_resolved", "err_internet_disconnected")
                        ):
                            if not self._wait_for_server_recovery(target_url, timeout_ms):
                                break
                            continue

                        # Auto-retry flaky form/data errors before deciding to skip or pause
                        if attempt_errors < max_auto_retries:
                            attempt_errors += 1
                            self._log(
                                f"{row_label}: Auto-retrying ({attempt_errors}/{max_auto_retries}) in 2s...",
                                "warn",
                            )
                            self._status("RUNNING", f"{row_label} auto-retry {attempt_errors}/{max_auto_retries}")
                            if self._sleep_interruptible(2.0):
                                break
                            continue

                        if skip_failed:
                            self._store.mark_row_failed(row_idx, err_text)
                            failed_this_run += 1
                            row_skipped_failed = True
                            self._log(
                                f"{row_label} marked FAILED after {attempt_errors} auto-retries — continuing remaining rows.",
                                "error",
                            )
                            self._emit_progress(start_ts, done_this_run, row_label)
                            break

                        # Manual pause mode when auto-skip is disabled
                        self._pause_event.set()
                        self._status("PAUSED_ERROR", f"{row_label}: {err_text[:100]}")
                        if self._wait_if_paused(auto_resume_otp=False):
                            break

                if test_one and (row_success or row_skipped_failed):
                    self._status(
                        "READY",
                        f"Test 1 Row {'passed' if row_success else 'marked FAILED'} ({row_label})",
                    )
                    self._log("Pre-flight Test 1 Row finished! Review browser before clicking Start All.", "success" if row_success else "warn")
                    break

            if self._stop_event.is_set():
                self._status("STOPPED", "Stopped by user")
                self._log("AutoFill stopped cleanly. Progress saved.", "warn")
        except Exception as exc:
            self._status("ERROR", str(exc)[:120])
            self._log(f"AutoFill error: {exc}", "error")
        finally:
            self._running = False
            set_keep_awake(False)
            self._emit({"type": "autofill_done", "summary": self._store.summary()})

    def _emit_progress(self, start_ts: float, done_this_run: int, current_row: str) -> None:
        s = self._store.summary()
        elapsed = max(0.001, time.monotonic() - start_ts)
        rpm = (done_this_run / elapsed) * 60.0 if done_this_run > 0 else 0.0
        eta_sec = (s["pending"] / (done_this_run / elapsed)) if done_this_run > 0 else 0.0
        pct = (s["completed"] / s["total"] * 100.0) if s["total"] > 0 else 0.0
        self._emit({
            "type": "autofill_progress",
            "total": s["total"],
            "completed": s["completed"],
            "failed": s["failed"],
            "pending": s["pending"],
            "percent": round(pct, 1),
            "rpm": round(rpm, 2),
            "eta_sec": int(eta_sec),
            "current_row": current_row,
        })
