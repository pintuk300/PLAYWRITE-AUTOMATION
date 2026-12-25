"""Dynamic JSON & Excel (.xlsx) reader/writer with atomic saves, deduplication & zero-trace clear."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

STATUS_KEY = "_autofill_status"
ERROR_KEY = "_autofill_error"
COMPLETED_VALUE = "completed"
FAILED_VALUE = "failed"
RESERVED_KEYS = {STATUS_KEY, ERROR_KEY}


def _normalize_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S") if (value.hour or value.minute or value.second) else value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def _find_json_record_list(obj: Any) -> tuple[list[dict[str, Any]], list[str | int]]:
    """Auto-detect top-level list or nested list of dicts in arbitrary JSON."""
    if isinstance(obj, list):
        if not obj or all(isinstance(x, dict) for x in obj):
            return obj, []
        # Fallback: wrap primitive list into row dicts? Only if no dict list exists.
        dict_items = [x for x in obj if isinstance(x, dict)]
        if dict_items:
            return dict_items, []
    best_list: list[dict[str, Any]] | None = None
    best_path: list[str | int] = []

    def _walk(node: Any, path: list[str | int]) -> None:
        nonlocal best_list, best_path
        if isinstance(node, list):
            if node and all(isinstance(x, dict) for x in node):
                if best_list is None or len(node) > len(best_list):
                    best_list = node
                    best_path = list(path)
            return
        if isinstance(node, dict):
            for k, v in node.items():
                _walk(v, path + [k])

    _walk(obj, [])
    if best_list is not None:
        return best_list, best_path
    if isinstance(obj, dict):
        return [obj], ["__SINGLE_OBJECT__"]
    raise ValueError("JSON file does not contain a list of records.")


def _set_nested_path(root: Any, path: list[str | int], value: Any) -> Any:
    if not path:
        return value
    if path == ["__SINGLE_OBJECT__"]:
        return value[0] if value else {}
    curr = root
    for seg in path[:-1]:
        curr = curr[seg]
    curr[path[-1]] = value
    return root


def atomic_write_bytes(dest: Path, data: bytes) -> None:
    """Atomically write bytes to destination using same-directory temp file + os.replace."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".afp_tmp_", suffix=dest.suffix, dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, dest)
    except Exception:
        try:
            if os.path.exists(tmp_name):
                os.remove(tmp_name)
        except Exception:
            pass
        raise


def atomic_write_json(dest: Path, payload: Any) -> None:
    encoded = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    atomic_write_bytes(dest, encoded)


def atomic_write_xlsx(dest: Path, headers: list[str], rows: list[dict[str, Any]], sheet_name: str = "Data") -> None:
    """Write a clean styled Excel file atomically with bold frozen header and auto column widths."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = (sheet_name or "Data")[:31]

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="F8FAFC", bold=True, size=11)
    header_align = Alignment(horizontal="left", vertical="center")

    clean_headers = list(headers)
    ws.append(clean_headers)
    for col_idx, _ in enumerate(clean_headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_align

    max_widths = [max(len(str(h)), 10) for h in clean_headers]
    for row in rows:
        vals = [row.get(h, "") for h in clean_headers]
        # Convert nested structures cleanly to JSON strings for Excel safety
        safe_vals = []
        for idx, v in enumerate(vals):
            if isinstance(v, (dict, list)):
                sv = json.dumps(v, ensure_ascii=False)
            elif v is None:
                sv = ""
            else:
                sv = v
            safe_vals.append(sv)
            width = min(max(len(str(sv)), 10) + 2, 60)
            if width > max_widths[idx]:
                max_widths[idx] = width
        ws.append(safe_vals)

    for col_idx, width in enumerate(max_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = min(width + 2, 62)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(max(1, len(clean_headers)))}{max(1, len(rows) + 1)}"

    fd, tmp_name = tempfile.mkstemp(prefix=".afp_tmp_", suffix=".xlsx", dir=str(dest.parent))
    os.close(fd)
    try:
        wb.save(tmp_name)
        wb.close()
        os.replace(tmp_name, dest)
    except Exception:
        try:
            wb.close()
        except Exception:
            pass
        try:
            if os.path.exists(tmp_name):
                os.remove(tmp_name)
        except Exception:
            pass
        raise


def compute_row_hash(row: dict[str, Any], exclude_keys: set[str] | None = None) -> str:
    """Stable SHA-256 hash of a normalized row dict for deduplication."""
    skip = exclude_keys or RESERVED_KEYS
    normalized = {
        str(k).strip(): _normalize_cell(v)
        for k, v in sorted(row.items(), key=lambda kv: str(kv[0]))
        if k not in skip
    }
    raw = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def normalize_date_for_input(value: str, target_type: str = "date") -> str:
    """Normalize common DD-MM-YYYY / DD/MM/YYYY / YYYY-MM-DD dates for HTML date inputs."""
    text = str(value or "").strip()
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y", "%m/%d/%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(text, fmt)
            return dt.strftime("%Y-%m-%d") if target_type == "date" else dt.strftime("%d-%m-%Y")
        except ValueError:
            continue
    return text


class DataStore:
    """Thread-safe in-RAM dataset store for AutoFill mode with atomic completion write-back."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.clear()

    def clear(self) -> None:
        with self._lock:
            self.file_path: Path | None = None
            self.file_type: str = ""  # "json" | "xlsx"
            self.sheet_name: str = ""
            self.sheets: list[str] = []
            self.columns: list[str] = []
            self.rows: list[dict[str, Any]] = []
            self.json_root: Any = None
            self.json_list_path: list[str | int] = []
            self.last_completed_index: int | None = None
            self.excel_status_col_idx: int | None = None

    def load_file(self, path: str, sheet_name: str | None = None) -> dict[str, Any]:
        p = Path(path)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        ext = p.suffix.lower()
        if ext == ".json":
            return self._load_json(p)
        if ext in (".xlsx", ".xlsm"):
            return self._load_xlsx(p, sheet_name=sheet_name)
        if ext == ".xls":
            raise ValueError("Legacy .xls format is not supported directly. Please Save As .xlsx in Excel/LibreOffice and upload again.")
        raise ValueError(f"Unsupported file type '{ext}'. Please use .xlsx, .xlsm, or .json.")

    def _load_json(self, p: Path) -> dict[str, Any]:
        raw = p.read_text(encoding="utf-8-sig")
        parsed = json.loads(raw)
        records, list_path = _find_json_record_list(parsed)

        cols_seen: dict[str, None] = {}
        normalized_rows: list[dict[str, Any]] = []
        for rec in records:
            if not isinstance(rec, dict):
                continue
            row = dict(rec)
            normalized_rows.append(row)
            for k in row.keys():
                if k not in RESERVED_KEYS:
                    cols_seen[str(k)] = None

        with self._lock:
            self.file_path = p
            self.file_type = "json"
            self.sheet_name = ""
            self.sheets = []
            self.json_root = parsed
            self.json_list_path = list_path
            self.rows = normalized_rows
            self.columns = list(cols_seen.keys())
            self.last_completed_index = None
            self.excel_status_col_idx = None
        return self.summary()

    def _load_xlsx(self, p: Path, sheet_name: str | None = None) -> dict[str, Any]:
        wb = load_workbook(filename=str(p), data_only=True)
        try:
            sheets = list(wb.sheetnames)
            if not sheets:
                raise ValueError("Excel workbook has no sheets.")
            chosen = sheet_name if (sheet_name and sheet_name in sheets) else sheets[0]
            ws = wb[chosen]

            raw_rows = list(ws.iter_rows(values_only=True))
            if not raw_rows:
                raise ValueError(f"Sheet '{chosen}' is empty.")

            header_row = raw_rows[0]
            headers: list[str] = []
            used_names: dict[str, int] = {}
            for idx, h in enumerate(header_row):
                name = str(h).strip() if h is not None and str(h).strip() else f"Column_{idx + 1}"
                if name in used_names:
                    used_names[name] += 1
                    name = f"{name}_{used_names[name]}"
                else:
                    used_names[name] = 0
                headers.append(name)

            status_col_idx: int | None = None
            if STATUS_KEY in headers:
                status_col_idx = headers.index(STATUS_KEY) + 1

            records: list[dict[str, Any]] = []
            for r_values in raw_rows[1:]:
                if not r_values or all(v is None or str(v).strip() == "" for v in r_values):
                    continue
                row: dict[str, Any] = {}
                for c_idx, col_name in enumerate(headers):
                    val = r_values[c_idx] if c_idx < len(r_values) else ""
                    row[col_name] = _normalize_cell(val)
                records.append(row)

            visible_cols = [h for h in headers if h not in RESERVED_KEYS]
        finally:
            wb.close()

        with self._lock:
            self.file_path = p
            self.file_type = "xlsx"
            self.sheet_name = chosen
            self.sheets = sheets
            self.json_root = None
            self.json_list_path = []
            self.rows = records
            self.columns = visible_cols
            self.last_completed_index = None
            self.excel_status_col_idx = status_col_idx
        return self.summary()

    def is_row_completed(self, index: int) -> bool:
        with self._lock:
            if index < 0 or index >= len(self.rows):
                return True
            val = str(self.rows[index].get(STATUS_KEY, "")).strip().lower()
            return val == COMPLETED_VALUE

    def is_row_failed(self, index: int) -> bool:
        with self._lock:
            if index < 0 or index >= len(self.rows):
                return False
            val = str(self.rows[index].get(STATUS_KEY, "")).strip().lower()
            return val == FAILED_VALUE

    def next_pending_index(self, start_from: int = 0) -> int | None:
        """Return next row index that is neither completed nor already marked failed."""
        with self._lock:
            for idx in range(max(0, start_from), len(self.rows)):
                val = str(self.rows[idx].get(STATUS_KEY, "")).strip().lower()
                if val not in (COMPLETED_VALUE, FAILED_VALUE):
                    return idx
            return None

    def get_row(self, index: int) -> dict[str, Any]:
        with self._lock:
            return dict(self.rows[index])

    def mark_row_status(self, index: int, status: str) -> None:
        """Persist completion status atomically to the source file."""
        with self._lock:
            if index < 0 or index >= len(self.rows) or not self.file_path:
                return
            self.rows[index][STATUS_KEY] = status
            if status == COMPLETED_VALUE:
                self.rows[index][ERROR_KEY] = ""
                self.last_completed_index = index
            elif self.last_completed_index == index:
                self.last_completed_index = None
            self._persist_locked()

    def mark_row_failed(self, index: int, error_reason: str) -> None:
        """Persist failed status + error reason atomically so remaining rows continue uninterrupted."""
        with self._lock:
            if index < 0 or index >= len(self.rows) or not self.file_path:
                return
            self.rows[index][STATUS_KEY] = FAILED_VALUE
            self.rows[index][ERROR_KEY] = str(error_reason or "Failed")[:300]
            if self.last_completed_index == index:
                self.last_completed_index = None
            self._persist_locked()

    def reset_failed_rows(self) -> dict[str, Any]:
        """Reset all failed rows back to pending (never touching completed rows) atomically."""
        with self._lock:
            reset_count = 0
            for row in self.rows:
                if str(row.get(STATUS_KEY, "")).strip().lower() == FAILED_VALUE:
                    row[STATUS_KEY] = ""
                    row[ERROR_KEY] = ""
                    reset_count += 1
            if reset_count > 0 and self.file_path:
                self._persist_locked()
            return {"reset_count": reset_count, "summary": self.summary()}

    def unmark_last_row(self) -> dict[str, Any]:
        """Revert the most recently completed row back to pending for false-positive recovery."""
        with self._lock:
            target_idx = self.last_completed_index
            if target_idx is None:
                # Fallback: scan backwards for latest completed row
                for idx in range(len(self.rows) - 1, -1, -1):
                    if str(self.rows[idx].get(STATUS_KEY, "")).strip().lower() == COMPLETED_VALUE:
                        target_idx = idx
                        break
            if target_idx is None:
                raise ValueError("No completed row available to unmark.")
            self.rows[target_idx][STATUS_KEY] = ""
            self.last_completed_index = None
            self._persist_locked()
            return {"unmarked_index": target_idx, "summary": self.summary()}

    def _persist_locked(self) -> None:
        if not self.file_path:
            return
        if self.file_type == "json":
            updated_root = _set_nested_path(self.json_root, self.json_list_path, self.rows)
            atomic_write_json(self.file_path, updated_root)
            return

        if self.file_type == "xlsx":
            wb = load_workbook(filename=str(self.file_path))
            try:
                ws = wb[self.sheet_name] if self.sheet_name in wb.sheetnames else wb.active
                headers = [str(c.value).strip() if c.value is not None else "" for c in ws[1]]
                if STATUS_KEY in headers:
                    status_col = headers.index(STATUS_KEY) + 1
                else:
                    status_col = len(headers) + 1
                    ws.cell(row=1, column=status_col, value=STATUS_KEY)
                    headers.append(STATUS_KEY)

                if ERROR_KEY in headers:
                    err_col = headers.index(ERROR_KEY) + 1
                else:
                    err_col = len(headers) + 1
                    ws.cell(row=1, column=err_col, value=ERROR_KEY)
                    headers.append(ERROR_KEY)

                base_cols = [h for h in headers if h not in RESERVED_KEYS]
                # Match non-empty data rows sequentially to in-RAM rows
                data_idx = 0
                for excel_row in range(2, ws.max_row + 1):
                    vals = [ws.cell(row=excel_row, column=headers.index(h) + 1).value for h in base_cols] if base_cols else [ws.cell(row=excel_row, column=1).value]
                    if all(v is None or str(v).strip() == "" for v in vals):
                        continue
                    if data_idx < len(self.rows):
                        status_val = self.rows[data_idx].get(STATUS_KEY, "")
                        err_val = self.rows[data_idx].get(ERROR_KEY, "")
                        ws.cell(row=excel_row, column=status_col, value=status_val)
                        ws.cell(row=excel_row, column=err_col, value=err_val)
                    data_idx += 1

                fd, tmp_name = tempfile.mkstemp(prefix=".afp_tmp_", suffix=".xlsx", dir=str(self.file_path.parent))
                os.close(fd)
                try:
                    wb.save(tmp_name)
                    wb.close()
                    os.replace(tmp_name, self.file_path)
                except Exception:
                    try:
                        if os.path.exists(tmp_name):
                            os.remove(tmp_name)
                    except Exception:
                        pass
                    raise
            except Exception:
                try:
                    wb.close()
                except Exception:
                    pass
                raise

    def summary(self) -> dict[str, Any]:
        with self._lock:
            total = len(self.rows)
            completed = sum(
                1 for r in self.rows if str(r.get(STATUS_KEY, "")).strip().lower() == COMPLETED_VALUE
            )
            failed = sum(
                1 for r in self.rows if str(r.get(STATUS_KEY, "")).strip().lower() == FAILED_VALUE
            )
            pending = total - completed - failed
            sample_row = dict(self.rows[0]) if self.rows else {}
            sample_row.pop(STATUS_KEY, None)
            sample_row.pop(ERROR_KEY, None)
            return {
                "loaded": self.file_path is not None,
                "file_path": str(self.file_path) if self.file_path else "",
                "file_name": self.file_path.name if self.file_path else "",
                "file_type": self.file_type,
                "sheet_name": self.sheet_name,
                "sheets": list(self.sheets),
                "columns": list(self.columns),
                "sample_row": sample_row,
                "total": total,
                "completed": completed,
                "failed": failed,
                "pending": pending,
            }
