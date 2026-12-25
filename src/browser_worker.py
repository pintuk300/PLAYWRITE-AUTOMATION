"""Dedicated single-thread Patchright worker with Queue command bridge & Network JSON Sniffer."""

from __future__ import annotations

import collections
import json
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from patchright.sync_api import BrowserContext, Page, Response, sync_playwright

from picker_script import (
    DETECT_OTP_CAPTCHA_JS,
    DETECT_SUBMIT_BUTTON_JS,
    DOM_SIGNATURE_JS,
    EXTRACT_LIST_JS,
    EXTRACT_TABLE_JS,
    FLASH_JS,
    PICKER_JS,
)
from system_utils import (
    bring_window_to_front_by_title,
    create_ephemeral_profile,
    detect_system_browser_channel,
    wipe_directory,
)


@dataclass
class _Command:
    fn: Callable[..., Any]
    args: tuple[Any, ...] = field(default_factory=tuple)
    kwargs: dict[str, Any] = field(default_factory=dict)
    event: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: Exception | None = None


def _extract_json_arrays(payload: Any, prefix: str = "") -> list[tuple[str, list[dict[str, Any]]]]:
    """Find all meaningful arrays of objects inside a JSON API response."""
    found: list[tuple[str, list[dict[str, Any]]]] = []
    if isinstance(payload, list):
        dict_rows = [r for r in payload if isinstance(r, dict)]
        if dict_rows and len(dict_rows) == len(payload):
            found.append((prefix or "$", dict_rows))
        return found
    if isinstance(payload, dict):
        for k, v in payload.items():
            sub_prefix = f"{prefix}.{k}" if prefix else str(k)
            found.extend(_extract_json_arrays(v, sub_prefix))
    return found


class BrowserWorker:
    """Owns the single Patchright sync_playwright instance on a dedicated daemon thread."""

    def __init__(self, event_cb: Callable[[dict[str, Any]], None]) -> None:
        self._event_cb = event_cb
        self._cmd_q: queue.Queue[_Command | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run_loop, name="afp-browser-worker", daemon=True)
        self._started = False
        self._alive = True

        # Owned strictly by worker thread
        self._pw: Any = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._profile_dir: str | None = None
        self._active_channel: str = ""
        self._current_url: str = ""

        # Thread-safe sniffer buffer (last 20 JSON API payloads, RAM-only)
        self._sniff_lock = threading.Lock()
        self._sniffed_apis: collections.deque[dict[str, Any]] = collections.deque(maxlen=20)
        self._sniff_seq: int = 0

        # Pick session state
        self._pick_callback: Callable[[dict[str, Any]], None] | None = None
        self._pick_seq: int = 0
        self._pick_params: tuple[str, str, str, dict[str, Any] | None, int] | None = None

    def start(self) -> None:
        if not self._started:
            self._started = True
            self._thread.start()

    def stop(self) -> None:
        if not self._alive:
            return
        self._alive = False
        try:
            self.call(self._close_browser_internal, timeout=8.0)
        except Exception:
            pass
        self._cmd_q.put(None)
        if self._thread.is_alive():
            self._thread.join(timeout=5.0)
        wipe_directory(self._profile_dir)
        self._profile_dir = None

    def call(self, fn: Callable[..., Any], *args: Any, timeout: float | None = 120.0, **kwargs: Any) -> Any:
        """Execute a callable synchronously inside the single Patchright worker thread."""
        self.start()
        if threading.current_thread() is self._thread:
            return fn(*args, **kwargs)
        cmd = _Command(fn=fn, args=args, kwargs=kwargs)
        self._cmd_q.put(cmd)
        finished = cmd.event.wait(timeout=timeout)
        if not finished:
            raise TimeoutError("Browser worker command timed out.")
        if cmd.error is not None:
            raise cmd.error
        return cmd.result

    def submit_async(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        """Queue a long-running task (AutoFill/Scraper) onto the worker thread without blocking UI."""
        self.start()
        self._cmd_q.put(_Command(fn=fn, args=args, kwargs=kwargs))

    def _run_loop(self) -> None:
        try:
            while True:
                picking = self._pick_callback is not None
                q_timeout = 0.015 if picking else 0.08
                pump_ms = 15 if picking else 40
                try:
                    cmd = self._cmd_q.get(timeout=q_timeout)
                except queue.Empty:
                    # Pump Patchright's event loop promptly while picking so 1-click
                    # expose_binding callbacks fire in <20ms without lag.
                    if self.has_open_page():
                        try:
                            assert self._page is not None
                            self._page.wait_for_timeout(pump_ms)
                        except Exception:
                            pass
                    continue
                if cmd is None:
                    break
                try:
                    cmd.result = cmd.fn(*cmd.args, **cmd.kwargs)
                except Exception as exc:
                    cmd.error = exc
                    if not cmd.event.is_set():
                        # Async job error broadcast
                        self.emit({"type": "log", "level": "error", "message": str(exc)})
                finally:
                    cmd.event.set()
        finally:
            self._close_browser_internal()
            if self._pw is not None:
                try:
                    self._pw.stop()
                except Exception:
                    pass
                self._pw = None

    def emit(self, payload: dict[str, Any]) -> None:
        try:
            self._event_cb(payload)
        except Exception:
            pass

    # --- Internal helpers (worker thread only) ---

    def _ensure_pw(self) -> Any:
        if self._pw is None:
            self._pw = sync_playwright().start()
        return self._pw

    def has_open_page(self) -> bool:
        try:
            return self._page is not None and not self._page.is_closed()
        except Exception:
            return False

    def get_page(self) -> Page:
        if not self.has_open_page():
            raise RuntimeError("Browser is not open. Click 'Open Browser' first.")
        assert self._page is not None
        return self._page

    def _on_dialog(self, dialog: Any) -> None:
        try:
            msg = dialog.message
            self.emit({"type": "log", "level": "info", "message": f"Auto-handled browser dialog: {msg[:120]}"})
            dialog.accept()
        except Exception:
            try:
                dialog.dismiss()
            except Exception:
                pass

    def _on_response(self, response: Response) -> None:
        try:
            req = response.request
            if req.resource_type not in ("xhr", "fetch"):
                return
            ct = (response.headers.get("content-type") or "").lower()
            if "json" not in ct:
                return
            if response.status < 200 or response.status >= 300:
                return
            body = response.body()
            if not body or len(body) > 4_000_000:
                return
            parsed = json.loads(body.decode("utf-8", errors="replace"))
            arrays = _extract_json_arrays(parsed)
            if not arrays:
                return
            # Choose largest array of objects
            arrays.sort(key=lambda pair: len(pair[1]), reverse=True)
            best_path, best_rows = arrays[0]
            if not best_rows:
                return
            headers_seen: dict[str, None] = {}
            for r in best_rows[:50]:
                for k in r.keys():
                    headers_seen[str(k)] = None

            with self._sniff_lock:
                self._sniff_seq += 1
                entry = {
                    "id": self._sniff_seq,
                    "url": response.url,
                    "json_path": best_path,
                    "count": len(best_rows),
                    "headers": list(headers_seen.keys()),
                    "rows": best_rows,
                    "timestamp": time.strftime("%H:%M:%S"),
                }
                self._sniffed_apis.append(entry)

            self.emit({
                "type": "api_sniffed",
                "api": {
                    "id": entry["id"],
                    "url": entry["url"],
                    "json_path": entry["json_path"],
                    "count": entry["count"],
                    "headers": entry["headers"][:12],
                    "timestamp": entry["timestamp"],
                },
            })
        except Exception:
            pass

    def _cleanup_picker_all_frames(self, page: Page, only_sid: int | None = None) -> None:
        if only_sid is None:
            cleanup_js = "() => { if (window.__AFP_PICKER__ && window.__AFP_PICKER__.active) window.__AFP_PICKER__.cleanup(); }"
        else:
            cleanup_js = (
                "(sid) => { if (window.__AFP_PICKER__ && window.__AFP_PICKER__.active "
                "&& window.__AFP_PICKER__.sessionId === sid) window.__AFP_PICKER__.cleanup(); }"
            )
        for frame in list(page.frames):
            try:
                if not frame.is_detached():
                    if only_sid is None:
                        frame.evaluate(cleanup_js)
                    else:
                        frame.evaluate(cleanup_js, only_sid)
            except Exception:
                pass

    def _inject_picker_into_frame(
        self,
        frame: Any,
        mode: str,
        label: str,
        prev_selector: str,
        queue_info: dict[str, Any] | None,
        session_id: int,
    ) -> bool:
        try:
            if frame.is_detached():
                return False
            frame.evaluate(
                """([m, lbl, prev, qInfo, sid]) => {
                    window.__AFP_PICK_MODE__ = m;
                    window.__AFP_PICK_LABEL__ = lbl;
                    window.__AFP_PICK_PREV_SELECTOR__ = prev;
                    window.__AFP_PICK_QUEUE__ = qInfo || null;
                    window.__AFP_PICK_SESSION__ = sid;
                }""",
                [mode, label, prev_selector, queue_info, session_id],
            )
            frame.evaluate(PICKER_JS)
            return True
        except Exception:
            return False

    def _on_dom_content_loaded(self, page: Page) -> None:
        if self._pick_callback is None or self._pick_params is None:
            return
        if page is not self._page:
            return
        mode, label, prev_selector, queue_info, session_id = self._pick_params
        for frame in list(page.frames):
            self._inject_picker_into_frame(frame, mode, label, prev_selector, queue_info, session_id)

    def _attach_page_listeners(self, page: Page) -> None:
        page.on("dialog", self._on_dialog)
        page.on("response", self._on_response)
        page.on("domcontentloaded", lambda: self._on_dom_content_loaded(page))

        def _handle_pick(_source: Any, payload: Any) -> None:
            if not isinstance(payload, dict):
                return
            incoming_sid = payload.get("session_id")
            if incoming_sid is not None and incoming_sid != self._pick_seq:
                # Ignore stale result from an earlier pick session.
                return
            cb = self._pick_callback
            self._pick_callback = None
            self._pick_params = None
            # Defer cross-frame cleanup off the expose_binding stack to avoid
            # Playwright sync RPC re-entrancy deadlocks during pointerdown.
            self.submit_async(self._cleanup_picker_all_frames, page, incoming_sid)
            if cb:
                threading.Thread(target=cb, args=(payload,), daemon=True).start()

        try:
            page.expose_binding("__afp_pick_result", _handle_pick)
        except Exception:
            pass

    def _sync_active_page(self) -> None:
        """If the user clicked a link opening a new tab, follow the latest open tab."""
        if self._context is None:
            return
        try:
            open_pages = [p for p in self._context.pages if not p.is_closed()]
            if not open_pages:
                return
            if self._page is None or self._page.is_closed():
                self._page = open_pages[-1]
        except Exception:
            pass

    def _on_new_page(self, new_page: Page) -> None:
        try:
            new_page.set_default_timeout(600_000)
            self._attach_page_listeners(new_page)
            self._page = new_page
        except Exception:
            pass

    def open_browser(self, url: str = "", timeout_ms: int = 600_000, headless: bool = False) -> dict[str, Any]:
        """Launch or reuse Google Chrome (Edge fallback) with ephemeral profile and navigate to URL."""
        norm_url = self._normalize_url(url)
        if not self.has_open_page():
            self._close_browser_internal()
            pw = self._ensure_pw()
            self._profile_dir = create_ephemeral_profile()
            channels = detect_system_browser_channel()
            last_err: Exception | None = None
            for ch in channels:
                try:
                    self._context = pw.chromium.launch_persistent_context(
                        user_data_dir=self._profile_dir,
                        channel=ch,
                        headless=headless,
                        no_viewport=True,
                        args=["--disable-blink-features=AutomationControlled"],
                    )
                    self._active_channel = ch
                    break
                except Exception as exc:
                    last_err = exc
            if self._context is None:
                raise RuntimeError(f"Could not launch Google Chrome or Microsoft Edge: {last_err}")

            self._context.on("page", self._on_new_page)
            pages = self._context.pages
            self._page = pages[0] if pages else self._context.new_page()
            self._page.set_default_timeout(timeout_ms)
            self._attach_page_listeners(self._page)

        page = self.get_page()
        page.set_default_timeout(timeout_ms)
        if norm_url:
            self._current_url = norm_url
            try:
                page.goto(norm_url, wait_until="domcontentloaded", timeout=min(timeout_ms, 120_000))
            except Exception as exc:
                # Still keep browser open so slow servers or manual fixes work cleanly
                self.emit({"type": "log", "level": "warn", "message": f"Initial page load warning: {exc}"})
        try:
            page.bring_to_front()
        except Exception:
            pass
        return {"ok": True, "channel": self._active_channel, "url": page.url}

    def change_url_reset_session(self, url: str, timeout_ms: int = 600_000) -> dict[str, Any]:
        """Reset ephemeral browser profile & navigate cleanly to a new URL."""
        self.clear_sniffed_apis()
        self._close_browser_internal()
        return self.open_browser(url=url, timeout_ms=timeout_ms)

    def _close_browser_internal(self) -> None:
        self._pick_callback = None
        if self._context is not None:
            try:
                self._context.close()
            except Exception:
                pass
            self._context = None
        self._page = None
        if self._profile_dir:
            wipe_directory(self._profile_dir)
            self._profile_dir = None

    def _normalize_url(self, url: str) -> str:
        u = str(url or "").strip()
        if not u:
            return ""
        if u.startswith(("http://", "https://", "file://", "about:")):
            return u
        return "https://" + u

    def bring_to_front(self) -> None:
        self._sync_active_page()
        if self.has_open_page():
            try:
                page = self.get_page()
                page.bring_to_front()
                title = page.title() or ""
                if title and bring_window_to_front_by_title(title[:30]):
                    return
                if self._active_channel == "chrome":
                    bring_window_to_front_by_title("Google Chrome")
                elif self._active_channel == "msedge":
                    bring_window_to_front_by_title("Microsoft Edge")
            except Exception:
                pass

    def start_picker(
        self,
        mode: str,
        label: str,
        prev_selector: str,
        on_result: Callable[[dict[str, Any]], None],
        queue_info: dict[str, Any] | None = None,
        focus_browser: bool = True,
    ) -> dict[str, Any]:
        self._sync_active_page()
        page = self.get_page()
        # Clean up any previous overlay across all frames first
        self._cleanup_picker_all_frames(page)
        self._pick_seq += 1
        sid = self._pick_seq
        self._pick_callback = on_result
        self._pick_params = (mode, label, prev_selector, queue_info, sid)

        injected = 0
        for frame in list(page.frames):
            if self._inject_picker_into_frame(frame, mode, label, prev_selector, queue_info, sid):
                injected += 1
        if injected == 0:
            self._pick_callback = None
            self._pick_params = None
            raise RuntimeError("Could not inject picker into the current page (try reloading the website).")

        if focus_browser:
            self.bring_to_front()
        return {"ok": True, "session_id": sid, "frames": injected}

    def cancel_picker(self) -> dict[str, Any]:
        self._pick_seq += 1
        self._pick_callback = None
        self._pick_params = None
        if self.has_open_page():
            self._cleanup_picker_all_frames(self.get_page())
        return {"ok": True}

    def flash_selector(self, selector: str) -> dict[str, Any]:
        self._sync_active_page()
        page = self.get_page()
        total_count = 0
        for frame in list(page.frames):
            try:
                if frame.is_detached():
                    continue
                res = frame.evaluate(FLASH_JS, selector)
                if isinstance(res, dict) and res.get("count", 0) > 0:
                    total_count += int(res["count"])
            except Exception:
                continue
        if total_count > 0:
            self.bring_to_front()
        return {"ok": True, "found": total_count > 0, "count": total_count}

    def _build_scoped_locator(self, scope: Any, selector: str):
        sel = str(selector or "").strip()
        if not sel:
            raise ValueError("Empty selector.")
        if ">>>" in sel:
            parts = [p.strip() for p in sel.split(">>>") if p.strip()]
            loc = scope.locator(parts[0])
            for part in parts[1:]:
                loc = loc.locator(part)
            return loc
        return scope.locator(sel)

    def resolve_locator(self, page: Page, selector: str):
        """Resolve standard CSS or Shadow DOM (`>>>`) selectors on main frame or first matching iframe."""
        sel = str(selector or "").strip()
        if not sel:
            raise ValueError("Empty selector.")
        # Fast path: main frame
        main_loc = self._build_scoped_locator(page, sel)
        try:
            if main_loc.count() > 0:
                return main_loc
        except Exception:
            pass
        # Search all alive iframes (forms inside preview/embed/portal iframes)
        for frame in list(page.frames):
            if frame == page.main_frame:
                continue
            try:
                if frame.is_detached():
                    continue
                floc = self._build_scoped_locator(frame, sel)
                if floc.count() > 0:
                    return floc
            except Exception:
                continue
        return main_loc

    def find_visible_locator(self, page: Page, selector: str):
        """Find the first VISIBLE match across main frame and all alive iframes."""
        sel = str(selector or "").strip()
        if not sel:
            raise ValueError("Empty selector.")
        frames = [page.main_frame] + [f for f in list(page.frames) if f != page.main_frame]
        for frame in frames:
            try:
                if frame.is_detached():
                    continue
                loc = self._build_scoped_locator(frame, sel)
                cnt = loc.count()
                if cnt <= 0:
                    continue
                # Check up to first 10 matches so a hidden duplicate doesn't block a visible input
                for idx in range(min(cnt, 10)):
                    cand = loc.nth(idx)
                    try:
                        if cand.is_visible():
                            return cand
                    except Exception:
                        continue
            except Exception:
                continue
        return None

    def diagnose_selector(self, page: Page, selector: str) -> str:
        """Return a crisp human-readable explanation of why a selector isn't visible."""
        sel = str(selector or "").strip()
        if not sel:
            return "Selector is empty."
        total_frames = 0
        total_matches = 0
        hidden_in_frame = 0
        for frame in list(page.frames):
            try:
                if frame.is_detached():
                    continue
                total_frames += 1
                cnt = self._build_scoped_locator(frame, sel).count()
                if cnt > 0:
                    total_matches += cnt
                    if frame != page.main_frame:
                        hidden_in_frame += cnt
            except Exception:
                continue
        if total_matches == 0:
            return (
                f"0 matches found for \"{sel}\" across {total_frames} frame(s) on {page.url or 'current page'}."
            )
        if hidden_in_frame > 0:
            return (
                f"Found {total_matches} match(es) for \"{sel}\" (inside iframe), but element is hidden or off-screen."
            )
        return f"Found {total_matches} match(es) for \"{sel}\", but element is currently hidden/not visible."

    def detect_otp_or_captcha(self) -> dict[str, Any]:
        page = self.get_page()
        try:
            res = page.evaluate(DETECT_OTP_CAPTCHA_JS)
            if isinstance(res, dict) and res.get("detected"):
                return res
        except Exception:
            pass
        # Check accessible iframes too
        for frame in page.frames:
            if frame == page.main_frame:
                continue
            try:
                url = (frame.url or "").lower()
                if any(tok in url for tok in ("recaptcha", "hcaptcha", "turnstile")):
                    return {"detected": True, "kind": "CAPTCHA", "match": url[:80]}
                res = frame.evaluate(DETECT_OTP_CAPTCHA_JS)
                if isinstance(res, dict) and res.get("detected"):
                    return res
            except Exception:
                continue
        return {"detected": False, "kind": "", "match": ""}

    def detect_submit_button(self) -> dict[str, Any]:
        """Check main frame and all alive iframes for a visible Submit/Save button."""
        if not self.has_open_page():
            return {"found": False, "label": "", "tag": "", "reason": ""}
        page = self.get_page()
        for frame in [page.main_frame] + [f for f in list(page.frames) if f != page.main_frame]:
            try:
                if frame.is_detached():
                    continue
                res = frame.evaluate(DETECT_SUBMIT_BUTTON_JS)
                if isinstance(res, dict) and res.get("found"):
                    return res
            except Exception:
                continue
        return {"found": False, "label": "", "tag": "", "reason": ""}

    def get_dom_signature(self) -> dict[str, Any]:
        page = self.get_page()
        parts: list[str] = []
        total_len = 0
        url = ""
        try:
            url = page.url or ""
        except Exception:
            pass
        for frame in list(page.frames):
            try:
                if frame.is_detached():
                    continue
                sig = frame.evaluate(DOM_SIGNATURE_JS)
                if isinstance(sig, dict):
                    parts.append(f"{sig.get('url', '')}|{sig.get('len', 0)}|{sig.get('sig', '')}")
                    total_len += int(sig.get("len", 0) or 0)
            except Exception:
                continue
        return {"url": url, "len": total_len, "sig": "||".join(parts)}

    def is_server_error_page(self) -> tuple[bool, str]:
        """Detect blank page, browser error page, or HTTP 500/502/503/504 text indicators."""
        if not self.has_open_page():
            return True, "Browser page closed"
        page = self.get_page()
        try:
            url = (page.url or "").lower()
            if url.startswith("chrome-error://") or url.startswith("edge-error://"):
                return True, "Network/Connection error page"
            text = (page.evaluate("() => (document.body && document.body.innerText || '').trim()") or "")
            low = text.lower()
            error_markers = (
                "err_connection_timed_out",
                "err_name_not_resolved",
                "err_internet_disconnected",
                "502 bad gateway",
                "503 service unavailable",
                "504 gateway time-out",
                "504 gateway timeout",
                "500 internal server error",
                "this site can’t be reached",
                "this site can't be reached",
            )
            if len(text) < 600:
                for m in error_markers:
                    if m in low:
                        return True, f"Server error detected ({m})"
            if not text and url not in ("about:blank",):
                return True, "Blank white page"
        except Exception as exc:
            return True, f"Page unreachable: {exc}"
        return False, ""

    def extract_table(self, selector: str) -> dict[str, Any]:
        return self.get_page().evaluate(EXTRACT_TABLE_JS, selector)

    def extract_list(self, columns: list[dict[str, Any]]) -> dict[str, Any]:
        return self.get_page().evaluate(EXTRACT_LIST_JS, columns)

    def get_sniffed_apis(self) -> list[dict[str, Any]]:
        with self._sniff_lock:
            return [
                {
                    "id": e["id"],
                    "url": e["url"],
                    "json_path": e["json_path"],
                    "count": e["count"],
                    "headers": e["headers"][:12],
                    "timestamp": e["timestamp"],
                }
                for e in reversed(self._sniffed_apis)
            ]

    def get_sniffed_payload(self, api_id: int) -> dict[str, Any] | None:
        with self._sniff_lock:
            for e in self._sniffed_apis:
                if e["id"] == api_id:
                    return dict(e)
        return None

    def clear_sniffed_apis(self) -> None:
        with self._sniff_lock:
            self._sniffed_apis.clear()
