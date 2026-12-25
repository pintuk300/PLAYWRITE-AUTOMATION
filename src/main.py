"""AutoFillPro Universal v4 — Entry point, pywebview Dark Glassmorphism UI & JS-Python API bridge."""

from __future__ import annotations

import atexit
import json
import os
import shutil
import sys
import threading
from pathlib import Path
from typing import Any

# Ensure src/ is importable whether run as script or PyInstaller bundle
_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))


def _bootstrap_frozen_pythonnet() -> None:
    """Stage pythonnet & webview DLLs outside PyInstaller's _MEI* folder so .NET loads them cleanly."""
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return
    try:
        meipass = Path(getattr(sys, "_MEIPASS", ""))
        local_base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        app_cache = local_base / "AutoFillProUniversal"

        # 1. Stage pythonnet runtime
        src_rt = meipass / "pythonnet" / "runtime"
        src_dll = src_rt / "Python.Runtime.dll"
        if src_dll.exists():
            dst_rt = app_cache / "rt"
            dst_rt.mkdir(parents=True, exist_ok=True)
            dst_dll = dst_rt / "Python.Runtime.dll"
            for fname in ("Python.Runtime.dll", "Python.Runtime.deps.json"):
                s = src_rt / fname
                d = dst_rt / fname
                if s.exists() and (not d.exists() or d.stat().st_size != s.stat().st_size):
                    shutil.copy2(s, d)

            import clr_loader
            import pythonnet

            if not getattr(pythonnet, "_LOADED", False):
                if getattr(pythonnet, "_RUNTIME", None) is None:
                    pythonnet.set_runtime(clr_loader.get_netfx())
                assembly = pythonnet._RUNTIME.get_assembly(str(dst_dll))
                func = assembly.get_function("Python.Runtime.Loader.Initialize")
                if func(b"") == 0:
                    pythonnet._LOADER_ASSEMBLY = assembly
                    pythonnet._LOADED = True
                    atexit.register(pythonnet.unload)

        # 2. Stage webview/lib (WebView2 Core + WinForms + native WebView2Loader.dll)
        src_wv = meipass / "webview" / "lib"
        if src_wv.exists():
            dst_wv = app_cache / "webview_lib"
            for item in src_wv.rglob("*"):
                if item.is_file():
                    rel = item.relative_to(src_wv)
                    target = dst_wv / rel
                    if not target.exists() or target.stat().st_size != item.stat().st_size:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(item, target)

            import platform as _plat
            import webview.util as _wv_util

            _orig_interop = _wv_util.interop_dll_path

            def _staged_interop_dll_path(dll_name: str) -> str:
                name = dll_name
                if name == "WebBrowserInterop.dll":
                    name = (
                        "WebBrowserInterop.x64.dll"
                        if _plat.architecture()[0] == "64bit"
                        else "WebBrowserInterop.x86.dll"
                    )
                cand = dst_wv / name
                if cand.exists():
                    return str(cand)
                cand_native = dst_wv / "runtimes" / name / "native"
                if cand_native.exists():
                    return str(cand_native)
                return _orig_interop(dll_name)

            _wv_util.interop_dll_path = _staged_interop_dll_path
    except Exception:
        import traceback

        try:
            log_path = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AutoFillProUniversal" / "startup_err.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass


_bootstrap_frozen_pythonnet()

import webview  # noqa: E402

from automation_engine import AutoFillEngine  # noqa: E402
from browser_worker import BrowserWorker  # noqa: E402
from data_engine import DataStore, atomic_write_json, atomic_write_xlsx  # noqa: E402
from expr_engine import evaluate_expression, expr_is_truthy  # noqa: E402
from matcher import match_best_option, parse_dropdown_option  # noqa: E402
from rules_engine import BUILTIN_RULE_PRESETS, RuleLibrary, TableRulesEngine  # noqa: E402
from scraper_engine import ScraperEngine  # noqa: E402
from system_utils import bring_window_to_front_by_title, find_resource_dir, set_keep_awake  # noqa: E402


class AppBridge:
    """Thread-safe JS <-> Python bridge exposed to pywebview."""

    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._store = DataStore()
        self._worker = BrowserWorker(event_cb=self._push_event)
        self._autofill = AutoFillEngine(self._worker, self._store, self._push_event)
        self._scraper = ScraperEngine(self._worker, self._push_event)
        self._rules = TableRulesEngine(self._worker, self._push_event)
        self._rules_lookup_store = DataStore()
        self._rule_library = RuleLibrary()
        self._cleaned = False

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def _push_event(self, payload: dict[str, Any]) -> None:
        if not self._window:
            return
        try:
            encoded = json.dumps(payload, ensure_ascii=False)
            self._window.evaluate_js(f"window.__onBackendEvent && window.__onBackendEvent({encoded});")
        except Exception:
            pass

    def _safe_call(self, fn, *args, **kwargs) -> dict[str, Any]:
        try:
            data = fn(*args, **kwargs)
            if isinstance(data, dict) and "ok" in data:
                return data
            return {"ok": True, "data": data}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # --- File Dialogs & Data Loading ---

    def pick_data_file(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "Window not ready"}
        try:
            result = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=False,
                file_types=("Data Files (*.json;*.xlsx;*.xlsm)", "All files (*.*)"),
            )
            if not result:
                return {"ok": True, "cancelled": True}
            path = result[0]
            summary = self._store.load_file(path)
            return {"ok": True, "data": summary}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def load_data_file(self, path: str, sheet_name: str = "") -> dict[str, Any]:
        return self._safe_call(self._store.load_file, path, sheet_name or None)

    def remove_data_file(self) -> dict[str, Any]:
        self._store.clear()
        return {"ok": True, "data": self._store.summary()}

    def get_data_summary(self) -> dict[str, Any]:
        return {"ok": True, "data": self._store.summary()}

    def unmark_last_row(self) -> dict[str, Any]:
        if self._autofill.is_running():
            return {"ok": False, "error": "Pause or Stop AutoFill before unmarking the last row."}
        return self._safe_call(self._store.unmark_last_row)

    def retry_failed_rows(self, config: dict[str, Any]) -> dict[str, Any]:
        """Reset all failed rows to pending (keeping completed rows skipped!) and start AutoFill."""
        if self._autofill.is_running() or self._scraper.is_running():
            return {"ok": False, "error": "An automation job is already running."}
        res = self._store.reset_failed_rows()
        if res["reset_count"] == 0:
            return {"ok": False, "error": "No failed rows found to retry."}
        self._worker.submit_async(self._autofill.run, config, False)
        return {"ok": True, "data": res}

    def pick_output_file(self, fmt: str = "xlsx") -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "Window not ready"}
        try:
            ext = "xlsx" if fmt == "xlsx" else "json"
            ft = ("Excel Workbook (*.xlsx)",) if ext == "xlsx" else ("JSON File (*.json)",)
            result = self._window.create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename=f"scraped_data.{ext}",
                file_types=ft,
            )
            if not result:
                return {"ok": True, "cancelled": True}
            path = result if isinstance(result, str) else result[0]
            if not path.lower().endswith(f".{ext}"):
                path = f"{path}.{ext}"
            return {"ok": True, "path": path}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # --- Presets (.map.json / .scrape.json / .rule.json) ---

    def save_preset(self, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "Window not ready"}
        try:
            suffix_map = {"map": ".map.json", "scrape": ".scrape.json", "rule": ".rule.json"}
            suffix = suffix_map.get(kind, ".map.json")
            result = self._window.create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename=f"preset{suffix}",
                file_types=(f"Preset (*{suffix})", "JSON (*.json)"),
            )
            if not result:
                return {"ok": True, "cancelled": True}
            path = result if isinstance(result, str) else result[0]
            if not path.lower().endswith(".json"):
                path += suffix
            atomic_write_json(Path(path), payload)
            return {"ok": True, "path": path, "name": Path(path).name}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def load_preset(self, kind: str) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "Window not ready"}
        try:
            suffix_map = {"map": ".map.json", "scrape": ".scrape.json", "rule": ".rule.json"}
            suffix = suffix_map.get(kind, ".map.json")
            result = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=False,
                file_types=(f"Preset (*{suffix};*.json)", "All files (*.*)"),
            )
            if not result:
                return {"ok": True, "cancelled": True}
            path = result[0]
            parsed = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            return {"ok": True, "path": path, "name": Path(path).name, "data": parsed}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # --- Browser Control & Visual Picker ---

    def open_browser(self, url: str = "", timeout_ms: int = 600_000) -> dict[str, Any]:
        return self._safe_call(self._worker.call, self._worker.open_browser, url, int(timeout_ms), timeout=150.0)

    def change_url_reset(self, url: str = "", timeout_ms: int = 600_000) -> dict[str, Any]:
        return self._safe_call(self._worker.call, self._worker.change_url_reset_session, url, int(timeout_ms), timeout=150.0)

    def start_picker(
        self,
        mode: str,
        label: str,
        slot_id: str,
        prev_selector: str = "",
        queue_info: dict[str, Any] | None = None,
        focus_browser: bool = True,
    ) -> dict[str, Any]:
        def _on_pick(res: dict[str, Any]) -> None:
            res["slot_id"] = slot_id
            if res.get("status") == "picked" and res.get("mode") == "table":
                # Keep instant headers/row_count from picker; fallback to worker extract only if empty
                if not res.get("headers"):
                    try:
                        tdata = self._worker.call(self._worker.extract_table, res["selector"], timeout=10.0)
                        res["headers"] = tdata.get("headers", [])
                        res["row_count"] = len(tdata.get("rows", []))
                    except Exception as exc:
                        res["headers"] = []
                        res["row_count"] = 0
                        res["table_error"] = str(exc)
            self._push_event({"type": "pick_result", "result": res})

        return self._safe_call(
            self._worker.call,
            self._worker.start_picker,
            mode,
            label,
            prev_selector,
            _on_pick,
            queue_info if isinstance(queue_info, dict) else None,
            bool(focus_browser),
            timeout=30.0,
        )

    def focus_app_window(self) -> dict[str, Any]:
        ok = bring_window_to_front_by_title("AutoFillPro Universal v4", exact=False)
        return {"ok": True, "focused": ok}

    def focus_browser(self) -> dict[str, Any]:
        self._worker.call(self._worker.bring_to_front, timeout=10.0)
        return {"ok": True}

    def cancel_picker(self) -> dict[str, Any]:
        return self._safe_call(self._worker.call, self._worker.cancel_picker, timeout=15.0)

    def flash_verify(self, selector: str) -> dict[str, Any]:
        return self._safe_call(self._worker.call, self._worker.flash_selector, selector, timeout=20.0)

    # --- Network JSON API Sniffer ---

    def get_sniffed_apis(self) -> dict[str, Any]:
        return {"ok": True, "data": self._worker.get_sniffed_apis()}

    def clear_sniffed_apis(self) -> dict[str, Any]:
        self._worker.clear_sniffed_apis()
        return {"ok": True}

    # --- AutoFill Controls ---

    def start_autofill(self, config: dict[str, Any], test_one: bool = False) -> dict[str, Any]:
        if self._autofill.is_running() or self._scraper.is_running() or self._rules.is_running():
            return {"ok": False, "error": "An automation job is already running."}
        self._worker.submit_async(self._autofill.run, config, bool(test_one))
        return {"ok": True}

    def pause_autofill(self) -> dict[str, Any]:
        self._autofill.request_pause()
        self._push_event({"type": "autofill_status", "state": "PAUSED", "detail": "Paused by user"})
        return {"ok": True}

    def resume_autofill(self) -> dict[str, Any]:
        self._autofill.request_resume()
        self._push_event({"type": "autofill_status", "state": "RUNNING", "detail": "Resumed by user"})
        return {"ok": True}

    def stop_autofill(self) -> dict[str, Any]:
        self._autofill.request_stop()
        return {"ok": True}

    # --- Scraper Controls ---

    def start_scraper(self, config: dict[str, Any], test_one_page: bool = False) -> dict[str, Any]:
        if self._autofill.is_running() or self._scraper.is_running() or self._rules.is_running():
            return {"ok": False, "error": "An automation job is already running."}
        self._worker.submit_async(self._scraper.run, config, bool(test_one_page))
        return {"ok": True}

    def pause_scraper(self) -> dict[str, Any]:
        self._scraper.request_pause()
        self._push_event({"type": "scraper_status", "state": "PAUSED", "detail": "Paused by user"})
        return {"ok": True}

    def resume_scraper(self) -> dict[str, Any]:
        self._scraper.request_resume()
        self._push_event({"type": "scraper_status", "state": "RUNNING", "detail": "Resumed by user"})
        return {"ok": True}

    def stop_scraper(self) -> dict[str, Any]:
        self._scraper.request_stop()
        return {"ok": True}

    # --- Conditional Table Rules Controls ---

    def get_builtin_rule_presets(self) -> dict[str, Any]:
        return {"ok": True, "data": self._rule_library.list_all(include_builtins=False)}

    def get_optional_rule_templates(self) -> dict[str, Any]:
        return {"ok": True, "data": BUILTIN_RULE_PRESETS}

    def save_rule_to_library(self, rule: dict[str, Any]) -> dict[str, Any]:
        try:
            saved = self._rule_library.save(rule)
            return {
                "ok": True,
                "data": saved,
                "evicted": saved.get("evicted", []),
                "library": self._rule_library.list_all(),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def delete_rule_from_library(self, rule_id: str) -> dict[str, Any]:
        try:
            deleted = self._rule_library.delete(rule_id)
            return {"ok": True, "deleted": deleted, "library": self._rule_library.list_all()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def clear_all_rules_library(self) -> dict[str, Any]:
        try:
            removed = self._rule_library.clear_all()
            return {"ok": True, "removed": removed, "library": self._rule_library.list_all()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def toggle_rule_enabled(self, rule_id: str, enabled: bool) -> dict[str, Any]:
        try:
            updated = self._rule_library.set_enabled(rule_id, bool(enabled))
            if updated is None:
                return {"ok": False, "error": "Rule not found."}
            return {"ok": True, "data": updated, "library": self._rule_library.list_all()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def update_rule_quick(self, rule_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        try:
            updated = self._rule_library.update_quick(rule_id, patch if isinstance(patch, dict) else {})
            if updated is None:
                return {"ok": False, "error": "Rule not found."}
            return {"ok": True, "data": updated, "library": self._rule_library.list_all()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def pin_rule_to_top(self, rule_id: str) -> dict[str, Any]:
        try:
            updated = self._rule_library.pin_to_top(rule_id)
            if updated is None:
                return {"ok": False, "error": "Rule not found."}
            return {"ok": True, "data": updated, "library": self._rule_library.list_all()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def export_saved_rule(self, rule_id: str) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "Window not ready"}
        try:
            item = self._rule_library.get_rule(rule_id)
            if item is None:
                return {"ok": False, "error": "Rule not found."}
            rule = item["rule"]
            is_js = item.get("rule_type") == "js"
            ext = ".js" if is_js else ".rule.json"
            safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(item.get("name") or rule_id)).strip("_") or "rule"
            result = self._window.create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename=f"{safe_name}{ext}",
                file_types=(f"Rule (*{ext})", "All files (*.*)"),
            )
            if not result:
                return {"ok": True, "cancelled": True}
            path = Path(result if isinstance(result, str) else result[0])
            if is_js:
                if path.suffix.lower() != ".js":
                    path = path.with_suffix(".js")
                code = str(rule.get("js_code") or rule.get("custom_js_before") or rule.get("custom_js_row") or rule.get("custom_js_after") or "")
                from data_engine import atomic_write_bytes
                atomic_write_bytes(path, code.encode("utf-8"))
            else:
                if path.suffix.lower() != ".json":
                    path = Path(str(path) + ".rule.json")
                atomic_write_json(path, rule)
            return {"ok": True, "path": str(path), "name": path.name}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def match_rule_for_current_url(self) -> dict[str, Any]:
        try:
            def _get_url() -> str:
                return self._worker.get_page().url or ""

            url = self._worker.call(_get_url, timeout=10.0)
            matched = self._rule_library.match_url(url)
            return {"ok": True, "url": url, "matched": matched}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def run_custom_page_js(self, js_code: str, lookup_opts: dict[str, Any] | None = None) -> dict[str, Any]:
        opts = lookup_opts if isinstance(lookup_opts, dict) else {}
        summary = self._rules_lookup_store.summary()
        lookup_data = {
            "loaded": bool(self._rules_lookup_store.rows),
            "file_name": summary.get("file_name", ""),
            "columns": summary.get("columns", []),
            "rows": list(self._rules_lookup_store.rows) if self._rules_lookup_store.rows else [],
            "mode": str(opts.get("mode") or "off"),
            "page_column": str(opts.get("page_col") or ""),
            "key_column": str(opts.get("key_col") or ""),
            "value_column": str(opts.get("val_col") or ""),
        }
        return self._safe_call(self._worker.call, self._rules.run_custom_js, js_code, lookup_data, timeout=20.0)

    def pick_any_script_file(self, script_kind: str = "auto") -> dict[str, Any]:
        """Open a Custom Rule file: .rule.json / .json OR .js / .user.js."""
        if not self._window:
            return {"ok": False, "error": "Window not ready"}
        try:
            kind = str(script_kind or "auto").strip().lower()
            ft_map = {
                "auto": ("Rule and Script Files (*.rule.json;*.json;*.js;*.user.js)", "All files (*.*)"),
                "json": ("Rule JSON (*.rule.json;*.json)", "All files (*.*)"),
                "rule": ("Rule JSON (*.rule.json;*.json)", "All files (*.*)"),
                "js": ("JavaScript Userscript (*.js;*.user.js)", "All files (*.*)"),
            }
            result = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=False,
                file_types=ft_map.get(kind, ft_map["auto"]),
            )
            if not result:
                return {"ok": True, "cancelled": True}
            fp = Path(result[0])
            name_low = fp.name.lower()
            ext = fp.suffix.lower()
            if ext not in (".json", ".js"):
                raise ValueError("Only .rule.json / .json and .js / .user.js files are supported.")
            raw = fp.read_text(encoding="utf-8-sig")

            if kind in ("json", "rule") or name_low.endswith(".rule.json") or ext == ".json":
                parsed = json.loads(raw)
                if not isinstance(parsed, dict):
                    raise ValueError("Rule JSON must contain a root object { ... }.")
                return {"ok": True, "kind": "json", "name": fp.name, "path": str(fp), "data": parsed, "lines": raw.count("\n") + 1}

            import re as _re

            name_m = _re.search(r"//\s*@name\s+(.+)", raw)
            match_m = _re.search(r"//\s*@match\s+(.+)", raw)

            return {
                "ok": True,
                "kind": "js",
                "name": fp.name,
                "path": str(fp),
                "script_name": name_m.group(1).strip() if name_m else fp.stem,
                "url_pattern": match_m.group(1).strip() if match_m else "",
                "code": raw,
                "lines": len(raw.splitlines()),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def pick_js_script_file(self) -> dict[str, Any]:
        return self.pick_any_script_file("js")

    def test_rule_expression(
        self,
        expr: str,
        primary: str = "",
        secondary: str = "",
        status: str = "",
        row_id: str = "",
        score: float = 95.0,
        gap: float = 10.0,
        checked: bool = False,
    ) -> dict[str, Any]:
        env = {
            "id": str(row_id or ""),
            "primary": str(primary or ""),
            "secondary": str(secondary or ""),
            "status": str(status or ""),
            "score": float(score),
            "gap": float(gap),
            "checked": bool(checked),
            "matched": float(score) >= 90.0,
            "ambiguous": float(gap) < 3.0,
            "in_file": True,
            "lookup_value": "SAMPLE_VALUE",
            "row_number": 1,
        }
        ok, val, err = evaluate_expression(expr, env)
        if not ok:
            return {"ok": False, "error": err}
        return {"ok": True, "value": val, "truthy": expr_is_truthy(val)}

    def inspect_rules_table(self, table_selector: str = "") -> dict[str, Any]:
        return self._safe_call(self._worker.call, self._rules.inspect_table, table_selector, timeout=20.0)

    def test_name_match(
        self,
        primary_query: str,
        secondary_query: str,
        candidate_text: str,
        threshold: float = 90.0,
        primary_weight: float = 60.0,
        secondary_weight: float = 40.0,
        delimiter: str = "auto",
    ) -> dict[str, Any]:
        try:
            opt = {
                "value": "test",
                "text": str(candidate_text or "").strip(),
                "parsed": parse_dropdown_option(candidate_text, delimiter=delimiter),
            }
            res = match_best_option(
                primary_query=primary_query,
                secondary_query=secondary_query,
                options=[opt],
                threshold=float(threshold),
                min_gap=0.0,
                primary_weight=float(primary_weight),
                secondary_weight=float(secondary_weight),
                delimiter=delimiter,
                use_secondary=bool(str(secondary_query or "").strip()),
            )
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def pick_rules_report_file(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "Window not ready"}
        try:
            result = self._window.create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename="custom_rule_report.xlsx",
                file_types=("Excel Workbook (*.xlsx)",),
            )
            if not result:
                return {"ok": True, "cancelled": True}
            path = result if isinstance(result, str) else result[0]
            if not path.lower().endswith(".xlsx"):
                path += ".xlsx"
            return {"ok": True, "path": path}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def export_rules_report(self, path: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
        if not path:
            return {"ok": False, "error": "Select an Excel output path first."}
        try:
            dest = Path(path)
            if dest.suffix.lower() != ".xlsx":
                dest = dest.with_suffix(".xlsx")
            headers = [
                "Page",
                "Row #",
                "Key / ID",
                "Primary Name",
                "Secondary Name",
                "Status (Page)",
                "Decision",
                "Score %",
                "Primary %",
                "Secondary %",
                "Gap %",
                "Matched ID",
                "Matched Option",
                "Reason",
                "Timestamp",
            ]
            out_rows = [
                {
                    "Page": r.get("page", 1),
                    "Row #": r.get("row_number", 0),
                    "Key / ID": r.get("row_key", ""),
                    "Primary Name": r.get("primary", ""),
                    "Secondary Name": r.get("secondary", ""),
                    "Status (Page)": r.get("page_status", ""),
                    "Decision": r.get("decision", ""),
                    "Score %": r.get("score", 0),
                    "Primary %": r.get("primary_score", 0),
                    "Secondary %": r.get("secondary_score", 0),
                    "Gap %": r.get("gap", 0),
                    "Matched ID": r.get("matched_id", ""),
                    "Matched Option": r.get("matched_text", ""),
                    "Reason": r.get("reason", ""),
                    "Timestamp": r.get("timestamp", ""),
                }
                for r in (rows or [])
            ]
            atomic_write_xlsx(dest, headers, out_rows, sheet_name="TableRulesReport")
            return {"ok": True, "path": str(dest), "count": len(out_rows)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def pick_rules_lookup_file(self, data_kind: str = "auto") -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "Window not ready"}
        try:
            dk = str(data_kind or "auto").strip().lower()
            ft_map = {
                "excel": ("Excel Workbook (*.xlsx;*.xlsm)", "All files (*.*)"),
                "json": ("JSON File (*.json)", "All files (*.*)"),
                "auto": ("Excel and JSON Files (*.xlsx;*.xlsm;*.json)", "All files (*.*)"),
            }
            result = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=False,
                file_types=ft_map.get(dk, ft_map["auto"]),
            )
            if not result:
                return {"ok": True, "cancelled": True}
            summary = self._rules_lookup_store.load_file(result[0])
            return {"ok": True, "data": summary}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def load_rules_lookup_file(self, path: str, sheet_name: str = "") -> dict[str, Any]:
        return self._safe_call(self._rules_lookup_store.load_file, path, sheet_name or None)

    def remove_rules_lookup_file(self) -> dict[str, Any]:
        self._rules_lookup_store.clear()
        return {"ok": True, "data": self._rules_lookup_store.summary()}

    def start_table_rules(self, config: dict[str, Any], mode: str = "dry_run") -> dict[str, Any]:
        if self._autofill.is_running() or self._scraper.is_running() or self._rules.is_running():
            return {"ok": False, "error": "An automation job is already running."}
        safe_mode = mode if mode in ("dry_run", "live", "test_one", "submit_approved") else "dry_run"
        run_cfg = dict(config or {})
        if self._rules_lookup_store.rows:
            run_cfg["lookup_rows"] = list(self._rules_lookup_store.rows)
        self._worker.submit_async(self._rules.run, run_cfg, safe_mode)
        return {"ok": True}

    def pause_table_rules(self) -> dict[str, Any]:
        self._rules.request_pause()
        self._push_event({"type": "rules_status", "state": "PAUSED", "detail": "Paused by user"})
        return {"ok": True}

    def resume_table_rules(self) -> dict[str, Any]:
        self._rules.request_resume()
        self._push_event({"type": "rules_status", "state": "RUNNING", "detail": "Resumed by user"})
        return {"ok": True}

    def stop_table_rules(self) -> dict[str, Any]:
        self._rules.request_stop()
        self._push_event({"type": "rules_status", "state": "STOPPED", "detail": "Stopped by user"})
        return {"ok": True}

    def clear_rules_cache(self) -> dict[str, Any]:
        self._rules.clear_cache()
        return {"ok": True}

    # --- Global Reset / Cleanup ---

    def reset_all(self) -> dict[str, Any]:
        self._autofill.request_stop()
        self._scraper.request_stop()
        self._rules.request_stop()
        self._rules.clear_cache()
        self._rules_lookup_store.clear()
        self._store.clear()
        self._worker.clear_sniffed_apis()
        try:
            self._worker.call(self._worker._close_browser_internal, timeout=10.0)
        except Exception:
            pass
        set_keep_awake(False)
        return {"ok": True}

    def shutdown(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        self._autofill.request_stop()
        self._scraper.request_stop()
        self._rules.request_stop()
        self._store.clear()
        set_keep_awake(False)
        try:
            self._worker.stop()
        except Exception:
            pass


def main() -> None:
    ui_dir = find_resource_dir("ui")
    index_html = ui_dir / "index.html"
    if not index_html.exists():
        raise FileNotFoundError(f"UI index.html not found at {index_html}")

    bridge = AppBridge()
    atexit.register(bridge.shutdown)

    window = webview.create_window(
        title="AutoFillPro Universal v4",
        url=str(index_html),
        js_api=bridge,
        width=1280,
        height=820,
        min_size=(980, 660),
        background_color="#EDF2F7",
        text_select=True,
    )
    bridge.attach_window(window)

    def _on_closed() -> None:
        threading.Thread(target=bridge.shutdown, daemon=True).start()

    window.events.closed += _on_closed
    webview.start(debug=False)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback

        try:
            log_path = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AutoFillProUniversal" / "startup_err.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise
