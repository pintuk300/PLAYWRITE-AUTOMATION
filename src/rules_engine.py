"""Conditional Table Rules Engine — in-page row-wise automation for govt & enterprise portals.

Supports:
- Native <select> AND Select2 / custom searchable dropdowns (with optional Panchayat RAM cache!)
- Offline Hindi (Devanagari) <-> English 90% fuzzy dual-column name matching + tie/ambiguity guard
- Safe visual IF/THEN/ELSE conditional rules (zero eval/exec!)
- Dry-Run Preview (scan & score without submitting) + Submit Approved Rows + Live Auto-Run + Test 1 Row
- Optional multi-page pagination + atomic styled Excel (.xlsx) audit report
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from patchright.sync_api import Page

from browser_worker import BrowserWorker
from data_engine import atomic_write_json, atomic_write_xlsx
from expr_engine import evaluate_expression, expr_is_truthy
from matcher import (
    evaluate_condition_group,
    match_best_option,
    normalize_name,
    parse_dropdown_option,
)
from system_utils import play_alert_chime, set_keep_awake


# Built-in ready-to-use rule recipes (zero code needed — editable & exportable as .rule.json)
BUILTIN_RULE_PRESETS: list[dict[str, Any]] = [
    {
        "id": "pmayg_jobcard",
        "name": "PMAYG Job Card Matcher (Hindi/English 90%)",
        "description": (
            "Checks each row's checkbox, opens the searchable Job Card dropdown (cached once per Panchayat!), "
            "matches Head Name + Father/Husband Name in Hindi or English (>= 90%), selects exact Job Card & Submits."
        ),
        "url_hint": "https://pmayg.dord.gov.in/netiay/Survey/UpJobCardStSurvey.aspx",
        "url_pattern": "*pmayg.dord.gov.in*",
        "rule": {
            "preset_id": "pmayg_jobcard",
            "name": "PMAYG Job Card Matcher",
            "url_pattern": "*pmayg.dord.gov.in*",
            "highlight_rows": True,
            "custom_js_before": "",
            "custom_js_after": "",
            "table_selector": "table:has(input[type='checkbox'])",
            "row_selector": "tbody tr",
            "header_rows_skip": 0,
            "id_column": "Awaasplus ID",
            "primary_column": "Name of Head of House Hold",
            "secondary_column": "Father/Husband Name",
            "status_column": "Status",
            "use_secondary": True,
            "primary_weight": 60,
            "secondary_weight": 40,
            "threshold": 90,
            "min_gap": 3,
            "delimiter": "auto",
            "id_index": 0,
            "primary_index": 1,
            "secondary_index": 2,
            "checkbox_selector": "input[type='checkbox']",
            "checkbox_action": "check",
            "dropdown_selector": "select, .select2-selection, [role='combobox']",
            "dropdown_search_selector": "input.select2-search__field, input[type='search']",
            "cache_dropdown": True,
            "input_selector": "",
            "input_value_mode": "matched_id",
            "input_constant": "",
            "submit_selector": "input[type='submit'], button:has-text('Submit'), a:has-text('Submit')",
            "action_mode": "match_and_submit",
            "skip_if_checked": False,
            "skip_ambiguous": True,
            "verify_after_submit": True,
            "wait_after_checkbox_ms": 400,
            "wait_after_submit_ms": 900,
            "condition_logic": "AND",
            "expr_condition": "",
            "custom_js_row": "",
            "conditions": [
                {
                    "enabled": True,
                    "field": "Status",
                    "operator": "contains",
                    "value": "do not match",
                    "action": "proceed",
                }
            ],
            "on_no_match": "skip",
            "pagination_next_selector": "",
            "max_pages": 1,
        },
    },
    {
        "id": "generic_dropdown_match",
        "name": "Generic Table + Fuzzy Dropdown Match",
        "description": (
            "Works on ANY HTML table where each row needs a fuzzy Hindi/English dropdown selection "
            "and optional Submit click. Pick table, columns & buttons visually in Step 2."
        ),
        "url_hint": "",
        "url_pattern": "*",
        "rule": {
            "preset_id": "generic_dropdown_match",
            "name": "Generic Table Dropdown Matcher",
            "url_pattern": "*",
            "highlight_rows": True,
            "custom_js_before": "",
            "custom_js_after": "",
            "table_selector": "",
            "row_selector": "tbody tr",
            "header_rows_skip": 0,
            "id_column": "",
            "primary_column": "",
            "secondary_column": "",
            "status_column": "",
            "use_secondary": False,
            "primary_weight": 60,
            "secondary_weight": 40,
            "threshold": 90,
            "min_gap": 3,
            "delimiter": "auto",
            "id_index": 0,
            "primary_index": 1,
            "secondary_index": 2,
            "checkbox_selector": "",
            "checkbox_action": "check",
            "dropdown_selector": "",
            "dropdown_search_selector": "",
            "cache_dropdown": True,
            "input_selector": "",
            "input_value_mode": "matched_id",
            "input_constant": "",
            "submit_selector": "",
            "action_mode": "match_and_submit",
            "skip_if_checked": False,
            "skip_ambiguous": True,
            "verify_after_submit": True,
            "wait_after_checkbox_ms": 350,
            "wait_after_submit_ms": 800,
            "condition_logic": "AND",
            "expr_condition": "",
            "custom_js_row": "",
            "conditions": [],
            "on_no_match": "skip",
            "pagination_next_selector": "",
            "max_pages": 1,
        },
    },
    {
        "id": "conditional_row_action",
        "name": "Conditional Row Click / Checkbox Only",
        "description": (
            "Check/uncheck boxes or click Approve/Submit/Verify buttons strictly on rows matching "
            "your custom IF/THEN rules (Status, Name, Number, Hindi/English, Regex, Empty, etc.)."
        ),
        "url_hint": "",
        "url_pattern": "*",
        "rule": {
            "preset_id": "conditional_row_action",
            "name": "Conditional Row Click / Update",
            "url_pattern": "*",
            "highlight_rows": True,
            "custom_js_before": "",
            "custom_js_after": "",
            "table_selector": "",
            "row_selector": "tbody tr",
            "header_rows_skip": 0,
            "id_column": "",
            "primary_column": "",
            "secondary_column": "",
            "status_column": "",
            "use_secondary": False,
            "primary_weight": 100,
            "secondary_weight": 0,
            "threshold": 90,
            "min_gap": 3,
            "delimiter": "auto",
            "id_index": 0,
            "primary_index": 1,
            "secondary_index": 2,
            "checkbox_selector": "",
            "checkbox_action": "check",
            "dropdown_selector": "",
            "dropdown_search_selector": "",
            "cache_dropdown": False,
            "input_selector": "",
            "input_value_mode": "constant",
            "input_constant": "",
            "submit_selector": "",
            "action_mode": "action_only",
            "skip_if_checked": True,
            "skip_ambiguous": True,
            "verify_after_submit": False,
            "wait_after_checkbox_ms": 250,
            "wait_after_submit_ms": 600,
            "condition_logic": "AND",
            "expr_condition": "",
            "custom_js_row": "",
            "conditions": [],
            "on_no_match": "skip",
            "pagination_next_selector": "",
            "max_pages": 1,
        },
    },
]


# JS snippet to inspect any HTML table's headers, row count & sample row 1 (ASP.NET & nested-table safe)
INSPECT_TABLE_JS = """(tableSel) => {
  const clean = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  const getDirectRows = (t) => {
    const out = [];
    for (const child of Array.from(t.children || [])) {
      const tag = child.tagName;
      if (tag === 'TR') out.push(child);
      else if (tag === 'THEAD' || tag === 'TBODY' || tag === 'TFOOT') {
        for (const sub of Array.from(child.children || [])) {
          if (sub.tagName === 'TR') out.push(sub);
        }
      }
    }
    return out;
  };
  const getDirectCells = (tr) => Array.from(tr.children || []).filter(el => el.tagName === 'TH' || el.tagName === 'TD');

  const isUnique = (sel, target) => {
    try {
      const matches = document.querySelectorAll(sel);
      return matches.length === 1 && matches[0] === target;
    } catch (e) {
      return false;
    }
  };

  const buildUniqueTableSelector = (el) => {
    if (el.id && !/^\\d/.test(el.id) && !/\\d{5,}/.test(el.id)) {
      const s = '#' + CSS.escape(el.id);
      if (isUnique(s, el)) return s;
    }
    const parts = [];
    let cur = el;
    let depth = 0;
    while (cur && cur.nodeType === 1 && depth < 12) {
      depth++;
      const tag = cur.tagName.toLowerCase();
      if (tag === 'html' || tag === 'body') break;
      if (cur.id && !/^\\d/.test(cur.id)) {
        const idSel = '#' + CSS.escape(cur.id);
        parts.unshift(idSel);
        if (isUnique(parts.join(' > '), el)) return parts.join(' > ');
        break;
      }
      let seg = tag;
      const parent = cur.parentElement;
      if (parent) {
        const sibs = Array.from(parent.children).filter(c => c.tagName === cur.tagName);
        if (sibs.length > 1) {
          seg += `:nth-of-type(${sibs.indexOf(cur) + 1})`;
        }
      }
      parts.unshift(seg);
      const cand = parts.join(' > ');
      if (isUnique(cand, el)) return cand;
      cur = parent;
    }
    return parts.join(' > ') || 'table';
  };

  const analyzeTable = (t) => {
    const trs = getDirectRows(t);
    if (trs.length < 2) return null;
    // Find best header row (row with most TH cells, else first row with >=3 cells)
    let headerRow = null;
    let maxTh = 0;
    for (const tr of trs) {
      const cells = getDirectCells(tr);
      const thCnt = cells.filter(c => c.tagName === 'TH').length;
      if (thCnt > maxTh) { maxTh = thCnt; headerRow = tr; }
    }
    if (!headerRow || maxTh < 2) {
      headerRow = trs.find(tr => getDirectCells(tr).length >= 3) || trs[0];
    }
    const hCells = getDirectCells(headerRow);
    const headers = hCells.map((c, i) => clean(c.innerText) || `Column_${i + 1}`);
    const colCount = headers.length;
    const dataRows = trs.filter(tr => {
      if (tr === headerRow) return false;
      const tds = getDirectCells(tr).filter(c => c.tagName === 'TD');
      return tds.length >= Math.min(2, Math.max(1, colCount - 1));
    });
    if (dataRows.length === 0) return null;

    // Count controls ONLY inside direct own cells (never fooled by nested wrapper tables!)
    let ownControls = 0;
    let hasCb = false, hasDd = false, hasSub = false;
    for (const tr of dataRows.slice(0, 15)) {
      for (const td of getDirectCells(tr)) {
        if (td.querySelector('table')) continue;
        const cb = td.querySelector('input[type="checkbox"]');
        const dd = td.querySelector('select, .select2-selection, [role="combobox"]');
        const sb = td.querySelector('input[type="submit"], button');
        if (cb) { hasCb = true; ownControls++; }
        if (dd) { hasDd = true; ownControls++; }
        if (sb) { hasSub = true; ownControls++; }
      }
    }
    const hasNestedTable = !!t.querySelector('table');
    const score =
      (maxTh * 25) +
      (colCount * 18) +
      (Math.min(dataRows.length, 50) * 6) +
      (ownControls * 15) +
      (hasCb ? 40 : 0) +
      (hasDd ? 50 : 0) +
      (hasSub ? 30 : 0) -
      (hasNestedTable ? 600 : 0);

    return { table: t, headerRow, headers, colCount, dataRows, maxTh, hasCb, hasDd, hasSub, score };
  };

  let best = null;
  if (tableSel) {
    try {
      const explicit = document.querySelector(tableSel);
      if (explicit) best = analyzeTable(explicit);
    } catch (e) {}
  }
  if (!best) {
    for (const t of Array.from(document.querySelectorAll('table'))) {
      const info = analyzeTable(t);
      if (!info) continue;
      if (!best || info.score > best.score) best = info;
    }
  }
  if (!best) return { found: false, error: 'No data HTML table found on the page.' };

  const sampleCells = {};
  if (best.dataRows.length > 0) {
    getDirectCells(best.dataRows[0]).forEach((td, i) => {
      const h = best.headers[i] || `Column_${i + 1}`;
      sampleCells[h] = clean(td.innerText).slice(0, 120);
    });
  }

  return {
    found: true,
    selector: buildUniqueTableSelector(best.table),
    headers: best.headers,
    row_count: best.dataRows.length,
    sample_row: sampleCells,
    detected: {
      checkbox: best.hasCb,
      dropdown: best.hasDd,
      submit: best.hasSub,
    },
  };
}"""


READ_TABLE_ROWS_JS = """(tableSel) => {
  const clean = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  let table = null;
  try { table = document.querySelector(tableSel); } catch (e) {}
  if (!table) return { found: false, headers: [], rows: [] };

  const getDirectRows = (t) => {
    const out = [];
    for (const child of Array.from(t.children || [])) {
      const tag = child.tagName;
      if (tag === 'TR') out.push(child);
      else if (tag === 'THEAD' || tag === 'TBODY' || tag === 'TFOOT') {
        for (const sub of Array.from(child.children || [])) {
          if (sub.tagName === 'TR') out.push(sub);
        }
      }
    }
    return out;
  };
  const getDirectCells = (tr) => Array.from(tr.children || []).filter(el => el.tagName === 'TH' || el.tagName === 'TD');

  const trs = getDirectRows(table);
  let headerRow = null;
  let maxTh = 0;
  for (const tr of trs) {
    const thCnt = getDirectCells(tr).filter(c => c.tagName === 'TH').length;
    if (thCnt > maxTh) { maxTh = thCnt; headerRow = tr; }
  }
  if (!headerRow || maxTh < 2) {
    headerRow = trs.find(tr => getDirectCells(tr).length >= 3) || trs[0];
  }
  const headers = headerRow ? getDirectCells(headerRow).map((c, i) => clean(c.innerText) || `Column_${i + 1}`) : [];

  const dataRows = [];
  trs.forEach((tr, domIdx) => {
    if (tr === headerRow) return;
    const tds = getDirectCells(tr).filter(c => c.tagName === 'TD');
    if (tds.length < Math.min(2, Math.max(1, headers.length - 1))) return;
    const cells = {};
    tds.forEach((td, i) => {
      const h = headers[i] || `Column_${i + 1}`;
      cells[h] = clean(td.innerText);
    });
    const cb = tr.querySelector('input[type="checkbox"]');
    dataRows.push({
      dom_index: domIdx,
      row_number: dataRows.length + 1,
      cells,
      checkbox_present: !!cb,
      checkbox_checked: cb ? !!cb.checked : false,
      checkbox_disabled: cb ? !!cb.disabled : false,
      has_select: !!tr.querySelector('select, .select2-selection, [role="combobox"]'),
    });
  });

  return { found: true, headers, rows: dataRows };
}"""


READ_SELECT_OPTIONS_JS = """(el) => {
  const clean = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  const skipTokens = ['select', 'search job card', '--select--', 'choose', 'please select'];
  if (!el || el.tagName !== 'SELECT') return [];
  return Array.from(el.options || [])
    .map((o) => ({ value: String(o.value || ''), text: clean(o.textContent || o.label || '') }))
    .filter((o) => {
      if (!o.text) return false;
      const low = o.text.toLowerCase();
      if (o.value === '' || o.value === '0' || o.value === '-1') {
        if (skipTokens.some((tok) => low.includes(tok))) return false;
      }
      return true;
    });
}"""


READ_OPEN_DROPDOWN_OPTIONS_JS = """() => {
  const clean = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  const selectors = [
    '.select2-results__options .select2-results__option',
    'ul.select2-results .select2-result-label',
    '[role="listbox"] [role="option"]',
    '.choices__list--dropdown .choices__item--selectable',
    '.dropdown-menu.show .dropdown-item',
    '.chosen-results li.active-result',
  ];
  for (const sel of selectors) {
    const els = Array.from(document.querySelectorAll(sel));
    if (els.length > 0) {
      const items = els
        .map((el) => ({
          value: String(el.getAttribute('data-value') || el.getAttribute('data-select2-id') || ''),
          text: clean(el.innerText || el.textContent || ''),
          disabled: el.getAttribute('aria-disabled') === 'true' || el.classList.contains('loading-results') || el.classList.contains('select2-results__message'),
        }))
        .filter((o) => o.text && !o.disabled && !/^searching/i.test(o.text) && !/^no results/i.test(o.text));
      if (items.length > 0) return { kind: sel, items };
    }
  }
  return { kind: '', items: [] };
}"""


def _resolve_extra_action_value(
    action: dict[str, Any],
    *,
    entry: dict[str, Any],
    cells: dict[str, Any],
    lookup_row: dict[str, Any] | None,
    lookup_val: str,
    primary_val: str,
) -> str:
    """Resolve the value for an extra row Input or Dropdown action."""
    vmode = str(action.get("value_mode") or "constant").strip().lower()
    raw_val = str(action.get("value") or "")
    if vmode == "constant":
        return raw_val
    if vmode == "lookup_value":
        return str(lookup_val or "")
    if vmode == "lookup_col":
        if not isinstance(lookup_row, dict) or not raw_val.strip():
            return ""
        target = raw_val.strip().lower()
        for k, v in lookup_row.items():
            if str(k).strip().lower() == target:
                return "" if v is None else str(v)
        return ""
    if vmode == "row_col":
        return _safe_match_field(cells, raw_val.strip()) if raw_val.strip() else ""
    if vmode == "matched_id":
        return str(entry.get("matched_id") or entry.get("matched_text") or "")
    if vmode == "matched_text":
        return str(entry.get("matched_text") or "")
    if vmode == "primary":
        return str(primary_val or "")
    return raw_val


def _extract_relative_row_selector(raw_sel: str) -> str:
    """Best-effort convert a picked element selector into a row-relative selector."""
    s = str(raw_sel or "").strip()
    if not s:
        return ""
    # Strip leading table/tbody/tr parts if user picked inside a specific row,
    # keeping td/th column position so row actions never hit the wrong column.
    m = re.search(
        r"\btr(?::nth-[a-z-]+\(\d+\))?\s*>\s*((?:td|th)(?::nth-[a-z-]+\(\d+\))?\s*>\s*.+)$",
        s,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip()
    # Common ASP.NET GridView IDs like #ctl00_ContentPlaceHolder1_gv_ctl02_chkSelect -> suffix match
    if s.startswith("#") and re.search(r"_ctl\d+_", s, re.IGNORECASE):
        tail = re.split(r"_ctl\d+_", s, maxsplit=1, flags=re.IGNORECASE)[-1]
        if tail:
            return f"[id$='_{tail}']"
    return s


def _safe_rule_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "_", str(name or "").strip().lower()).strip("_")
    return (slug[:48] or f"rule_{int(time.time())}")


def _url_matches_pattern(url: str, pattern: str) -> bool:
    """Tampermonkey-style @match wildcard matching (case-insensitive)."""
    u = str(url or "").strip().lower()
    p = str(pattern or "").strip().lower()
    if not u or not p:
        return False
    if p == "*":
        return True
    # Allow comma-separated multiple URL patterns
    for part in p.split(","):
        tok = part.strip()
        if not tok:
            continue
        if not tok.startswith("*") and not tok.startswith("http"):
            tok = f"*{tok}*"
        if fnmatch.fnmatch(u, tok):
            return True
    return False


MAX_SAVED_RULES = 10


class RuleLibrary:
    """Persistent Tampermonkey-style local Rule Library (%LOCALAPPDATA%\\AutoFillProUniversal\\rules).

    Stores max 10 rules (both .rule.json and .js) ordered newest/pinned first (#1 -> #10).
    Adding an 11th new rule automatically evicts & deletes the bottom (#10) rule.
    """

    def __init__(self, base_dir: Path | None = None) -> None:
        if base_dir is not None:
            self._dir = Path(base_dir)
        else:
            base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
            self._dir = base / "AutoFillProUniversal" / "rules"
        self._dir.mkdir(parents=True, exist_ok=True)

    def _rule_path(self, rule_id: str) -> Path:
        safe = _safe_rule_id(rule_id)
        return self._dir / f"{safe}.rule.json"

    def _summarize_item(self, fp: Path, data: dict[str, Any]) -> dict[str, Any]:
        rid = str(data.get("preset_id") or fp.stem.replace(".rule", "")).strip()
        rtype = str(data.get("rule_type") or ("js" if data.get("js_code") and not data.get("dropdown_selector") and not data.get("table_selector") else "json")).strip().lower()
        if rtype not in ("js", "json"):
            rtype = "json"
        order_ns = int(data.get("order_ns") or 0)
        if order_ns <= 0:
            try:
                order_ns = int(fp.stat().st_mtime_ns)
            except Exception:
                order_ns = 0
        url_pat = str(data.get("url_pattern") or "*").strip() or "*"
        desc = str(data.get("description") or "").strip()
        if not desc:
            if rtype == "js":
                stage = str(data.get("js_stage") or "before")
                stage_lbl = {"before": "Whole Page", "row": "Per Row", "after": "After Table"}.get(stage, "Whole Page")
                lines = int(data.get("lines") or len(str(data.get("js_code") or "").splitlines()))
                desc = f"{stage_lbl} • {lines} line(s)"
            else:
                parts = []
                if data.get("action_mode") == "match_only":
                    parts.append("Match Only")
                elif data.get("action_mode") == "action_only":
                    parts.append("Checkbox / Click")
                else:
                    parts.append("Match & Submit")
                if data.get("threshold"):
                    parts.append(f"{int(float(data['threshold']))}%")
                if data.get("pagination_next_selector") and int(data.get("max_pages") or 1) > 1:
                    parts.append(f"Up to {int(data['max_pages'])} pages")
                desc = " • ".join(parts)
        return {
            "id": rid,
            "name": str(data.get("name") or rid),
            "rule_type": rtype,
            "description": desc,
            "url_pattern": url_pat,
            "url_hint": str(data.get("url_hint") or ""),
            "enabled": bool(data.get("enabled", True)),
            "builtin": False,
            "order_ns": order_ns,
            "updated_at": str(data.get("updated_at") or ""),
            "path": str(fp),
            "rule": data,
        }

    def list_all(self, include_builtins: bool = False) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        if include_builtins:
            for p in BUILTIN_RULE_PRESETS:
                items.append({
                    "id": p["id"],
                    "name": p["name"],
                    "rule_type": "json",
                    "description": p["description"],
                    "url_pattern": p.get("url_pattern", "*"),
                    "url_hint": p.get("url_hint", ""),
                    "enabled": True,
                    "builtin": True,
                    "order_ns": 0,
                    "updated_at": "",
                    "rule": dict(p["rule"]),
                })
        # User-saved rules on disk, ordered newest/pinned first (#1 -> #5)
        user_items: list[dict[str, Any]] = []
        try:
            for fp in self._dir.glob("*.rule.json"):
                try:
                    data = json.loads(fp.read_text(encoding="utf-8-sig"))
                    if not isinstance(data, dict):
                        continue
                    user_items.append(self._summarize_item(fp, data))
                except Exception:
                    continue
        except Exception:
            pass
        user_items.sort(key=lambda x: x.get("order_ns", 0), reverse=True)
        items.extend(user_items)
        return items

    def save(self, rule: dict[str, Any]) -> dict[str, Any]:
        payload = dict(rule or {})
        name = str(payload.get("name") or "Custom Rule").strip()
        rid = str(payload.get("preset_id") or "").strip()
        builtin_ids = {p["id"] for p in BUILTIN_RULE_PRESETS}
        if not rid or rid in builtin_ids:
            rid = f"user_{_safe_rule_id(name)}"
        rid = _safe_rule_id(rid)
        dest = self._rule_path(rid)

        # Check existing rules for FIFO eviction when adding a brand-new rule past MAX_SAVED_RULES (5)
        evicted_list: list[dict[str, str]] = []
        existing = self.list_all(include_builtins=False)
        is_update = any(x["id"] == rid for x in existing)
        if not is_update:
            while len(existing) >= MAX_SAVED_RULES:
                oldest = existing.pop()  # bottom (#5) rule
                old_fp = Path(oldest["path"]) if oldest.get("path") else self._rule_path(oldest["id"])
                try:
                    if old_fp.exists():
                        old_fp.unlink()
                except Exception:
                    pass
                evicted_list.append({"id": oldest["id"], "name": oldest["name"]})

        # Ensure strictly higher order_ns so newly added rule sits cleanly at #1
        max_ns = max((int(x.get("order_ns") or 0) for x in existing), default=0)
        now_ns = max(time.time_ns(), max_ns + 1)

        payload["preset_id"] = rid
        payload["name"] = name
        payload.setdefault("enabled", True)
        payload.setdefault("url_pattern", "*")
        payload["rule_type"] = str(payload.get("rule_type") or "json").strip().lower()
        if payload["rule_type"] not in ("js", "json"):
            payload["rule_type"] = "json"
        payload["order_ns"] = now_ns
        payload["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        atomic_write_json(dest, payload)
        return {
            "id": rid,
            "name": name,
            "path": str(dest),
            "rule": payload,
            "evicted": evicted_list,
        }

    def set_enabled(self, rule_id: str, enabled: bool) -> dict[str, Any] | None:
        fp = self._rule_path(rule_id)
        if not fp.exists():
            return None
        data = json.loads(fp.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return None
        data["enabled"] = bool(enabled)
        data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        atomic_write_json(fp, data)
        return self._summarize_item(fp, data)

    def update_quick(self, rule_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        fp = self._rule_path(rule_id)
        if not fp.exists():
            return None
        data = json.loads(fp.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return None
        allowed = {"name", "url_pattern", "threshold", "max_pages", "pagination_mode", "input_value_mode", "input_constant", "action_mode", "js_stage", "use_secondary", "cache_dropdown", "skip_if_checked", "skip_ambiguous", "highlight_rows"}
        for k, v in (patch or {}).items():
            if k in allowed:
                data[k] = v
        # Keep js_code synced to the selected hook stage
        if "js_stage" in (patch or {}) and data.get("js_code"):
            st = str(patch["js_stage"] or "before")
            data["custom_js_before"] = data["js_code"] if st == "before" else ""
            data["custom_js_row"] = data["js_code"] if st == "row" else ""
            data["custom_js_after"] = data["js_code"] if st == "after" else ""
        data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        atomic_write_json(fp, data)
        return self._summarize_item(fp, data)

    def pin_to_top(self, rule_id: str) -> dict[str, Any] | None:
        fp = self._rule_path(rule_id)
        if not fp.exists():
            return None
        data = json.loads(fp.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return None
        existing = self.list_all(include_builtins=False)
        max_ns = max((int(x.get("order_ns") or 0) for x in existing), default=0)
        data["order_ns"] = max(time.time_ns(), max_ns + 1)
        data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        atomic_write_json(fp, data)
        return self._summarize_item(fp, data)

    def get_rule(self, rule_id: str) -> dict[str, Any] | None:
        fp = self._rule_path(rule_id)
        if not fp.exists():
            return None
        data = json.loads(fp.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return None
        return self._summarize_item(fp, data)

    def delete(self, rule_id: str) -> bool:
        fp = self._rule_path(rule_id)
        if fp.exists():
            fp.unlink()
            return True
        return False

    def clear_all(self) -> int:
        removed = 0
        for item in self.list_all(include_builtins=False):
            fp = Path(item["path"]) if item.get("path") else self._rule_path(item["id"])
            try:
                if fp.exists():
                    fp.unlink()
                    removed += 1
            except Exception:
                pass
        return removed

    def match_url(self, url: str) -> dict[str, Any] | None:
        """Find best enabled user-saved rule matching current URL (never auto-loads unasked templates)."""
        if not url:
            return None
        candidates: list[tuple[int, int, dict[str, Any]]] = []
        for item in self.list_all(include_builtins=False):
            if not item.get("enabled", True):
                continue
            pat = str(item.get("url_pattern") or "").strip()
            if not pat or not _url_matches_pattern(url, pat):
                continue
            specificity = len(pat.replace("*", "")) + (100 if not item.get("builtin") else 0)
            if pat == "*":
                specificity -= 100
            candidates.append((specificity, int(item.get("order_ns") or 0), item))
        if not candidates:
            return None
        candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return candidates[0][2]


def _safe_match_field(cells: dict[str, str], col_name: str) -> str:
    if not col_name:
        return ""
    if col_name in cells:
        return str(cells[col_name] or "")
    target = col_name.strip().lower()
    for k, v in cells.items():
        if k.strip().lower() == target:
            return str(v or "")
    # Fuzzy header substring match (helpful when govt sites tweak whitespace/case)
    for k, v in cells.items():
        if target and (target in k.strip().lower() or k.strip().lower() in target):
            return str(v or "")
    return ""


class TableRulesEngine:
    """Runs inside BrowserWorker thread controlled via thread-safe Pause/Stop flags."""

    def __init__(self, worker: BrowserWorker, emit: Callable[[dict[str, Any]], None]) -> None:
        self._worker = worker
        self._emit = emit
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._running = False
        self._cached_options: list[dict[str, Any]] = []
        self._cached_sig: str = ""

    def is_running(self) -> bool:
        return self._running

    def request_stop(self) -> None:
        self._stop_event.set()
        self._pause_event.clear()

    def request_pause(self) -> None:
        self._pause_event.set()

    def request_resume(self) -> None:
        self._pause_event.clear()

    def clear_cache(self) -> None:
        self._cached_options = []
        self._cached_sig = ""

    def run_custom_js(self, js_code: str, lookup_data: dict[str, Any] | None = None) -> Any:
        """Execute optional Tampermonkey-style JS safely inside the browser sandbox (never Python exec)."""
        code = str(js_code or "").strip()
        if not code:
            return None
        page = self._worker.get_page()
        # Always expose uploaded Excel/JSON condition data to browser JS scripts
        lk = dict(lookup_data) if isinstance(lookup_data, dict) else {"loaded": False, "file_name": "", "columns": [], "rows": []}
        rows = lk.get("rows") if isinstance(lk.get("rows"), list) else []
        page.evaluate(
            """(payload) => {
                window.__AFP_LOOKUP__ = payload;
                window.__AFP_DATA__ = Array.isArray(payload && payload.rows) ? payload.rows : [];
                // Lightweight zero-bloat GM_* compatibility shim for common userscripts
                if (typeof window.unsafeWindow === 'undefined') window.unsafeWindow = window;
                if (typeof window.GM_addStyle !== 'function') {
                    window.GM_addStyle = (css) => {
                        const s = document.createElement('style');
                        s.textContent = String(css || '');
                        (document.head || document.documentElement).appendChild(s);
                        return s;
                    };
                }
                if (typeof window.GM_getValue !== 'function') {
                    window.GM_getValue = (k, def) => {
                        try {
                            const raw = localStorage.getItem('afp_gm_' + String(k));
                            return raw === null ? def : JSON.parse(raw);
                        } catch (_) { return def; }
                    };
                }
                if (typeof window.GM_setValue !== 'function') {
                    window.GM_setValue = (k, v) => {
                        try { localStorage.setItem('afp_gm_' + String(k), JSON.stringify(v)); } catch (_) {}
                    };
                }
                if (typeof window.GM_deleteValue !== 'function') {
                    window.GM_deleteValue = (k) => {
                        try { localStorage.removeItem('afp_gm_' + String(k)); } catch (_) {}
                    };
                }
                if (typeof window.GM_log !== 'function') {
                    window.GM_log = (...args) => console.log('[AFP]', ...args);
                }
            }""",
            {**lk, "rows": rows},
        )
        # Support both raw statements and arrow/function expressions
        wrapped = code if re.match(r"^\s*(?:async\s+)?(?:\(|function\b|[A-Za-z_]\w*\s*=>)", code) else f"() => {{\n{code}\n}}"
        return page.evaluate(wrapped)

    def _highlight_row(self, row_loc: Any, decision: str, enabled: bool) -> None:
        if not enabled:
            return
        try:
            row_loc.evaluate(
                """(rowEl, dec) => {
                    const p = {
                        ok: ['#ECFDF5', '#10B981'],
                        warn: ['#FFFBEB', '#F59E0B'],
                        bad: ['#FFF1F2', '#EF4444'],
                    };
                    const k = ['DRY_RUN_MATCH', 'SUBMITTED', 'DONE'].includes(dec) ? 'ok' : (['ERROR', 'NO_OPTIONS'].includes(dec) ? 'bad' : 'warn');
                    rowEl.style.transition = 'background-color 180ms ease';
                    rowEl.style.backgroundColor = p[k][0];
                    rowEl.style.outline = `2px solid ${p[k][1]}`;
                    rowEl.style.outlineOffset = '-2px';
                }""",
                decision,
            )
        except Exception:
            pass

    def _log(self, msg: str, level: str = "info") -> None:
        self._emit({"type": "rules_log", "level": level, "message": msg})
        self._emit({"type": "log", "level": level, "message": f"[Rules] {msg}"})

    def _status(self, state: str, detail: str = "") -> None:
        self._emit({"type": "rules_status", "state": state, "detail": detail})

    def _sleep_interruptible(self, seconds: float) -> bool:
        end = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < end:
            if self._stop_event.is_set():
                return True
            time.sleep(0.05)
        return self._stop_event.is_set()

    def _wait_if_paused(self, auto_resume_otp: bool = False) -> bool:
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
            time.sleep(0.35)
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
                self._log(f"{kind} detected. Paused for human verification.", "warn")
                return self._wait_if_paused(auto_resume_otp=auto_resume_otp)
        except Exception:
            pass
        return self._stop_event.is_set()

    def inspect_table(self, table_selector: str = "") -> dict[str, Any]:
        """Find table & headers across main frame or iframes."""
        page = self._worker.get_page()
        for frame in [page.main_frame] + [f for f in list(page.frames) if f != page.main_frame]:
            try:
                if frame.is_detached():
                    continue
                res = frame.evaluate(INSPECT_TABLE_JS, table_selector or "")
                if isinstance(res, dict) and res.get("found"):
                    # Immediately flash the detected table so user visually confirms it!
                    try:
                        self._worker.flash_selector(res["selector"])
                    except Exception:
                        pass
                    return res
            except Exception:
                continue
        return {"found": False, "error": "No HTML table found on current page. Open the webpage with the table first."}

    def _find_table_frame(self, page: Page, table_selector: str):
        for frame in [page.main_frame] + [f for f in list(page.frames) if f != page.main_frame]:
            try:
                if frame.is_detached():
                    continue
                if frame.locator(table_selector).count() > 0:
                    return frame
            except Exception:
                continue
        return page.main_frame

    def _get_row_locator(self, frame: Any, table_selector: str, dom_index: int):
        """Locate a specific <tr> matching READ_TABLE_ROWS_JS getDirectRows() order exactly."""
        return frame.locator(
            f"{table_selector} > thead > tr, {table_selector} > tbody > tr, {table_selector} > tfoot > tr, {table_selector} > tr"
        ).nth(dom_index)

    def _find_in_row(self, row_loc: Any, raw_selector: str):
        """Find a visible element inside a row using relative or suffix-normalized selector."""
        sel = _extract_relative_row_selector(raw_selector)
        if not sel:
            return None
        # Split comma-separated fallback selectors safely
        parts = [p.strip() for p in sel.split(",") if p.strip()]
        for part in parts:
            try:
                loc = row_loc.locator(part)
                cnt = loc.count()
                for i in range(min(cnt, 5)):
                    cand = loc.nth(i)
                    if cand.is_visible():
                        return cand
            except Exception:
                continue
        # Fallback: try raw selector directly in row (e.g., hidden select2 backing <select>)
        for part in parts:
            try:
                loc = row_loc.locator(part)
                if loc.count() > 0:
                    return loc.first
            except Exception:
                continue
        return None

    def _close_any_open_dropdown(self, page: Page) -> None:
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass

    def _read_dropdown_options(
        self,
        frame: Any,
        page: Page,
        row_loc: Any,
        dropdown_selector: str,
        search_selector: str,
        wait_ms: int,
        delimiter: str,
        id_idx: int,
        p_idx: int,
        s_idx: int,
    ) -> list[dict[str, Any]]:
        """Read options from native <select> OR searchable custom/Select2 dropdown."""
        dd_loc = self._find_in_row(row_loc, dropdown_selector)
        if dd_loc is None:
            return []

        tag = ""
        try:
            tag = (dd_loc.evaluate("el => (el.tagName || '').toLowerCase()") or "").strip()
        except Exception:
            pass

        raw_items: list[dict[str, Any]] = []
        # 1. Native <select> (including backing <select> of Select2 — fastest & 100% complete!)
        if tag == "select":
            try:
                raw_items = dd_loc.evaluate(READ_SELECT_OPTIONS_JS) or []
            except Exception:
                raw_items = []
        # 2. If user clicked Select2 container, also check hidden backing <select> in same cell/row!
        if not raw_items:
            try:
                backing_sel = row_loc.locator("select").first
                if backing_sel.count() > 0:
                    raw_items = backing_sel.evaluate(READ_SELECT_OPTIONS_JS) or []
            except Exception:
                pass

        # 3. Custom JS / AJAX Select2 dropdown: open it & scrape visible options list
        if not raw_items:
            try:
                dd_loc.scroll_into_view_if_needed(timeout=4000)
                dd_loc.click(timeout=5000)
                deadline = time.monotonic() + max(1.5, min(wait_ms / 1000.0, 12.0))
                while time.monotonic() < deadline and not self._stop_event.is_set():
                    res = frame.evaluate(READ_OPEN_DROPDOWN_OPTIONS_JS)
                    if isinstance(res, dict) and res.get("items"):
                        raw_items = res["items"]
                        break
                    # Try main page if dropdown portal is appended to document.body
                    if frame != page.main_frame:
                        res2 = page.main_frame.evaluate(READ_OPEN_DROPDOWN_OPTIONS_JS)
                        if isinstance(res2, dict) and res2.get("items"):
                            raw_items = res2["items"]
                            break
                    time.sleep(0.15)
                self._close_any_open_dropdown(page)
            except Exception:
                self._close_any_open_dropdown(page)

        # Parse & deduplicate options
        seen: set[str] = set()
        parsed_opts: list[dict[str, Any]] = []
        for item in raw_items:
            txt = re.sub(r"\s+", " ", str(item.get("text", "") or "")).strip()
            if not txt or txt in seen:
                continue
            seen.add(txt)
            parsed_opts.append({
                "value": str(item.get("value", "") or ""),
                "text": txt,
                "parsed": parse_dropdown_option(txt, delimiter, id_idx, p_idx, s_idx),
            })
        return parsed_opts

    def _run_extra_row_actions(
        self,
        page: Page,
        row_loc: Any,
        extra_actions: list[dict[str, Any]],
        *,
        row_num: int,
        entry: dict[str, Any],
        cells: dict[str, Any],
        lookup_row: dict[str, Any] | None,
        lookup_val: str,
        primary_val: str,
    ) -> int:
        """Execute unlimited extra checkbox/input/dropdown/click actions inside a single table row."""
        done = 0
        for idx, act in enumerate(extra_actions, start=1):
            if not isinstance(act, dict) or act.get("enabled") is False:
                continue
            sel = str(act.get("selector") or "").strip()
            if not sel:
                continue
            kind = str(act.get("kind") or "input").strip().lower()
            label = str(act.get("label") or f"{kind} #{idx}").strip()
            el = self._find_in_row(row_loc, sel)
            if el is None:
                raise RuntimeError(f"Extra field '{label}' not found in row {row_num}.")
            el.scroll_into_view_if_needed(timeout=4000)

            if kind == "checkbox":
                vmode = str(act.get("value_mode") or "check").strip().lower()
                try:
                    checked = bool(el.is_checked())
                except Exception:
                    checked = False
                if vmode == "toggle":
                    el.click(timeout=5000)
                elif vmode == "uncheck":
                    if checked:
                        try:
                            el.set_checked(False, timeout=5000)
                        except Exception:
                            el.click(timeout=5000)
                else:
                    if not checked:
                        try:
                            el.set_checked(True, timeout=5000)
                        except Exception:
                            el.click(timeout=5000)
                try:
                    el.dispatch_event("change")
                except Exception:
                    pass
                done += 1
            elif kind == "input":
                val = _resolve_extra_action_value(
                    act, entry=entry, cells=cells, lookup_row=lookup_row, lookup_val=lookup_val, primary_val=primary_val
                )
                el.fill(val, timeout=5000)
                try:
                    el.dispatch_event("change")
                except Exception:
                    pass
                done += 1
            elif kind == "dropdown":
                target = _resolve_extra_action_value(
                    act, entry=entry, cells=cells, lookup_row=lookup_row, lookup_val=lookup_val, primary_val=primary_val
                ).strip()
                if not target:
                    continue
                tag = ""
                try:
                    tag = str(el.evaluate("e => (e.tagName || '').toLowerCase()"))
                except Exception:
                    tag = ""
                if tag == "select":
                    chosen = el.evaluate(
                        """(sel, tgt) => {
                            const low = String(tgt || '').trim().toLowerCase();
                            const opts = Array.from(sel.options || []);
                            let hit = opts.find(o => String(o.value || '').trim().toLowerCase() === low)
                                || opts.find(o => String(o.text || '').trim().toLowerCase() === low)
                                || opts.find(o => String(o.text || '').trim().toLowerCase().includes(low));
                            return hit ? String(hit.value) : null;
                        }""",
                        target,
                    )
                    if chosen is None:
                        raise RuntimeError(f"Option '{target}' not found in dropdown '{label}' (row {row_num}).")
                    el.select_option(value=chosen, timeout=5000)
                    try:
                        el.dispatch_event("change")
                    except Exception:
                        pass
                else:
                    el.click(timeout=5000)
                    self._sleep_interruptible(0.2)
                    try:
                        srch = page.locator("input.select2-search__field, input[type='search']").first
                        if srch.is_visible():
                            srch.fill(target, timeout=4000)
                            self._sleep_interruptible(0.2)
                    except Exception:
                        pass
                    page.keyboard.press("Enter")
                done += 1
            elif kind == "click":
                el.click(timeout=6000)
                self._sleep_interruptible(0.25)
                done += 1
        return done

    def _select_dropdown_option(
        self,
        frame: Any,
        page: Page,
        row_loc: Any,
        dropdown_selector: str,
        search_selector: str,
        option: dict[str, Any],
        timeout_ms: int,
    ) -> None:
        """Select a matched option cleanly in native <select>, Select2, or custom searchable dropdown."""
        opt_val = str(option.get("value", "") or "").strip()
        opt_text = str(option.get("text", "") or "").strip()
        parsed = option.get("parsed") or {}
        search_token = str(parsed.get("id") or opt_text[:30]).strip()

        # Fast path: native <select> (or hidden Select2 backing <select>)
        select_loc = None
        dd_loc = self._find_in_row(row_loc, dropdown_selector)
        if dd_loc is not None:
            try:
                if (dd_loc.evaluate("el => (el.tagName || '').toLowerCase()") or "") == "select":
                    select_loc = dd_loc
            except Exception:
                pass
        if select_loc is None:
            try:
                cand = row_loc.locator("select").first
                if cand.count() > 0:
                    select_loc = cand
            except Exception:
                pass

        if select_loc is not None:
            try:
                is_visible = select_loc.is_visible()
            except Exception:
                is_visible = False
            try:
                if opt_val:
                    select_loc.select_option(value=opt_val, force=not is_visible, timeout=5000)
                else:
                    select_loc.select_option(label=opt_text, force=not is_visible, timeout=5000)
                # Fire jQuery/Select2/ASP.NET change events so UI display & UpdatePanel sync
                select_loc.evaluate(
                    """el => {
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true }));
                        if (window.jQuery) { try { window.jQuery(el).trigger('change'); } catch (e) {} }
                    }"""
                )
                return
            except Exception:
                # Fall through to UI click/search selection if backing select rejected forced change
                pass

        # UI path: click visible dropdown container, type exact Job Card ID/text, click exact option
        if dd_loc is None:
            raise RuntimeError("Could not find dropdown inside row.")
        dd_loc.scroll_into_view_if_needed(timeout=4000)
        dd_loc.click(timeout=6000)
        time.sleep(0.18)

        # Find search input inside open dropdown (Select2 / custom search)
        search_candidates = []
        if search_selector:
            search_candidates.extend([p.strip() for p in search_selector.split(",") if p.strip()])
        search_candidates.extend([
            "input.select2-search__field",
            ".select2-container--open input",
            "input[type='search']",
            ".choices__input--cloned",
        ])
        for sc_sel in search_candidates:
            for scope in (frame, page.main_frame):
                try:
                    si = scope.locator(sc_sel).first
                    if si.count() > 0 and si.is_visible():
                        si.fill(search_token, timeout=3000)
                        time.sleep(0.25)
                        break
                except Exception:
                    continue
            else:
                continue
            break

        # Click exact matching option item (or press Enter)
        opt_selectors = [
            ".select2-results__options .select2-results__option",
            "ul.select2-results .select2-result-label",
            "[role='listbox'] [role='option']",
            ".choices__list--dropdown .choices__item--selectable",
            ".chosen-results li.active-result",
        ]
        deadline = time.monotonic() + min(timeout_ms / 1000.0, 8.0)
        while time.monotonic() < deadline and not self._stop_event.is_set():
            for scope in (frame, page.main_frame):
                for osel in opt_selectors:
                    try:
                        loc = scope.locator(osel)
                        cnt = loc.count()
                        # Exact ID or full text match first
                        for i in range(min(cnt, 40)):
                            cand = loc.nth(i)
                            if not cand.is_visible():
                                continue
                            ct = re.sub(r"\s+", " ", (cand.inner_text() or "").strip())
                            if ct == opt_text or (search_token and search_token in ct):
                                cand.click(timeout=4000)
                                return
                    except Exception:
                        continue
            time.sleep(0.15)
        # Fallback: press Enter on highlighted result
        page.keyboard.press("Enter")

    def _ensure_checkbox(self, row_loc: Any, checkbox_selector: str, action: str, wait_ms: int) -> bool:
        """Check/uncheck/toggle row checkbox. Returns True if element was interacted with."""
        cb_loc = self._find_in_row(row_loc, checkbox_selector)
        if cb_loc is None:
            return False
        try:
            checked = bool(cb_loc.is_checked())
        except Exception:
            checked = False
        try:
            if action == "check" and not checked:
                cb_loc.scroll_into_view_if_needed(timeout=4000)
                cb_loc.check(timeout=5000)
            elif action == "uncheck" and checked:
                cb_loc.scroll_into_view_if_needed(timeout=4000)
                cb_loc.uncheck(timeout=5000)
            elif action == "toggle":
                cb_loc.scroll_into_view_if_needed(timeout=4000)
                cb_loc.click(timeout=5000)
            else:
                return True
        except Exception:
            cb_loc.click(force=True, timeout=5000)
        if wait_ms > 0:
            self._sleep_interruptible(wait_ms / 1000.0)
        return True

    def _wait_row_postback(self, frame: Any, table_selector: str, row_key: str, prev_status: str, wait_ms: int, timeout_ms: int) -> None:
        """Wait gently for ASP.NET UpdatePanel / AJAX postback to finish after Submit."""
        if wait_ms > 0:
            self._sleep_interruptible(wait_ms / 1000.0)
        # Wait briefly if page has active jQuery/ASP.NET loading state
        deadline = time.monotonic() + min(timeout_ms / 1000.0, 12.0)
        while time.monotonic() < deadline and not self._stop_event.is_set():
            try:
                busy = frame.evaluate(
                    """() => {
                        if (window.Sys && window.Sys.WebForms && window.Sys.WebForms.PageRequestManager) {
                            try {
                                if (window.Sys.WebForms.PageRequestManager.getInstance().get_isInAsyncPostBack()) return true;
                            } catch (e) {}
                        }
                        if (window.jQuery && window.jQuery.active > 0) return true;
                        return false;
                    }"""
                )
                if not busy:
                    break
            except Exception:
                break
            time.sleep(0.15)

    def _build_ctx(
        self,
        row: dict[str, Any],
        match_res: dict[str, Any] | None = None,
        lookup_row: dict[str, Any] | None = None,
        lookup_val: str = "",
    ) -> dict[str, Any]:
        ctx = dict(row.get("cells") or {})
        ctx["_row_number"] = row.get("row_number", 0)
        ctx["row_number"] = row.get("row_number", 0)
        ctx["_checkbox_checked"] = bool(row.get("checkbox_checked", False))
        ctx["checked"] = bool(row.get("checkbox_checked", False))
        ctx["in_file"] = lookup_row is not None
        ctx["lookup_value"] = lookup_val
        if isinstance(lookup_row, dict):
            for lk, lv in lookup_row.items():
                slug = re.sub(r"[^a-z0-9]+", "_", str(lk).lower()).strip("_")
                ctx[f"file_{slug}"] = lv
                ctx[f"File: {lk}"] = lv
        if match_res:
            ctx["_score"] = match_res.get("score", 0.0)
            ctx["score"] = match_res.get("score", 0.0)
            ctx["Score %"] = match_res.get("score", 0.0)
            ctx["_primary_score"] = match_res.get("primary_score", 0.0)
            ctx["primary_score"] = match_res.get("primary_score", 0.0)
            ctx["_secondary_score"] = match_res.get("secondary_score", 0.0)
            ctx["secondary_score"] = match_res.get("secondary_score", 0.0)
            ctx["gap"] = match_res.get("gap", 0.0)
            ctx["_matched"] = bool(match_res.get("matched", False))
            ctx["matched"] = bool(match_res.get("matched", False))
            ctx["_ambiguous"] = bool(match_res.get("ambiguous", False))
            ctx["ambiguous"] = bool(match_res.get("ambiguous", False))
        else:
            ctx["_score"] = 0.0
            ctx["score"] = 0.0
            ctx["Score %"] = 0.0
            ctx["primary_score"] = 0.0
            ctx["secondary_score"] = 0.0
            ctx["gap"] = 0.0
            ctx["_matched"] = False
            ctx["matched"] = False
            ctx["_ambiguous"] = False
            ctx["ambiguous"] = False
        return ctx

    def _eval_custom_expr(
        self,
        rule: dict[str, Any],
        row: dict[str, Any],
        primary_val: str,
        secondary_val: str,
        page_status: str,
        row_key: str,
        match_res: dict[str, Any] | None = None,
        lookup_row: dict[str, Any] | None = None,
        lookup_val: str = "",
    ) -> tuple[bool, str]:
        expr = str(rule.get("expr_condition") or "").strip()
        if not expr:
            return True, ""
        env = self._build_ctx(row, match_res, lookup_row=lookup_row, lookup_val=lookup_val)
        env.update({
            "id": row_key,
            "primary": primary_val,
            "secondary": secondary_val,
            "status": page_status,
            "cells": dict(row.get("cells") or {}),
        })
        ok, val, err = evaluate_expression(expr, env)
        if not ok:
            return False, f"Formula error: {err}"
        if not expr_is_truthy(val):
            return False, f"Formula returned FALSE ({expr[:60]})"
        return True, f"Formula TRUE ({val})"

    def _check_pre_conditions(
        self,
        rule: dict[str, Any],
        row: dict[str, Any],
        lookup_row: dict[str, Any] | None = None,
        lookup_val: str = "",
    ) -> tuple[bool, str]:
        """Evaluate non-score conditions before interacting with the row."""
        conditions = rule.get("conditions") or []
        pre_conds = [
            c for c in conditions
            if isinstance(c, dict)
            and c.get("enabled", True)
            and not str(c.get("operator", "")).startswith("score_")
            and c.get("operator") not in ("is_matched", "is_ambiguous")
            and str(c.get("field", "")).strip() != "Score %"
        ]
        if not pre_conds:
            return True, ""
        # Group skip vs proceed conditions cleanly
        proceed_conds = [c for c in pre_conds if str(c.get("action", "proceed")).lower() != "skip"]
        skip_conds = [c for c in pre_conds if str(c.get("action", "proceed")).lower() == "skip"]
        ctx = self._build_ctx(row, lookup_row=lookup_row, lookup_val=lookup_val)
        logic = str(rule.get("condition_logic", "AND") or "AND")

        if skip_conds:
            hit, reason = evaluate_condition_group(skip_conds, "OR", ctx)
            if hit:
                return False, f"Skip rule hit: {reason}"

        if proceed_conds:
            ok, reason = evaluate_condition_group(proceed_conds, logic, ctx)
            if not ok:
                return False, f"Condition not met: {reason}"
            return True, reason

        return True, ""

    def _check_post_match_conditions(self, rule: dict[str, Any], row: dict[str, Any], match_res: dict[str, Any]) -> tuple[bool, str]:
        conditions = rule.get("conditions") or []
        post_conds = [
            c for c in conditions
            if isinstance(c, dict)
            and c.get("enabled", True)
            and (
                str(c.get("operator", "")).startswith("score_")
                or c.get("operator") in ("is_matched", "is_ambiguous")
                or str(c.get("field", "")).strip() == "Score %"
            )
        ]
        if not post_conds:
            return True, ""
        proceed_conds = [c for c in post_conds if str(c.get("action", "proceed")).lower() != "skip"]
        skip_conds = [c for c in post_conds if str(c.get("action", "proceed")).lower() == "skip"]
        ctx = self._build_ctx(row, match_res)
        logic = str(rule.get("condition_logic", "AND") or "AND")

        if skip_conds:
            hit, reason = evaluate_condition_group(skip_conds, "OR", ctx)
            if hit:
                return False, f"Skip rule hit: {reason}"
        if proceed_conds:
            ok, reason = evaluate_condition_group(proceed_conds, logic, ctx)
            if not ok:
                return False, f"Match condition not met: {reason}"
        return True, ""

    def _emit_progress(self, results: list[dict[str, Any]], total: int, current: str = "") -> None:
        matched = sum(1 for r in results if r["decision"] in ("DRY_RUN_MATCH", "SUBMITTED", "DONE"))
        submitted = sum(1 for r in results if r["decision"] in ("SUBMITTED", "DONE"))
        skipped = sum(1 for r in results if r["decision"].startswith("SKIPPED") or r["decision"] in ("LOW_SCORE", "AMBIGUOUS", "NO_MATCH", "ERROR"))
        self._emit({
            "type": "rules_progress",
            "total": total,
            "processed": len(results),
            "matched": matched,
            "submitted": submitted,
            "skipped": skipped,
            "current": current,
            "rows": results[-200:],
        })

    def _export_report_if_set(self, report_path: str, results: list[dict[str, Any]]) -> str:
        if not report_path or not results:
            return ""
        try:
            dest = Path(report_path)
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
                for r in results
            ]
            atomic_write_xlsx(dest, headers, out_rows, sheet_name="TableRulesReport")
            return str(dest)
        except Exception as exc:
            self._log(f"Could not save audit Excel report: {exc}", "warn")
            return ""

    def run(self, config: dict[str, Any], mode: str = "dry_run") -> None:
        """Execute Table Rules job inside the BrowserWorker thread.

        mode:
          - "dry_run": Scan rows, cache dropdown options, calculate scores & rules WITHOUT submitting.
          - "live": Execute all rows end-to-end obeying conditions & threshold.
          - "test_one": Execute ONLY the first eligible row.
          - "submit_approved": Submit only row_numbers/row_keys explicitly approved by the user after Dry-Run.
        """
        if self._running:
            return
        self._running = True
        self._stop_event.clear()
        self._pause_event.clear()
        set_keep_awake(True)

        results: list[dict[str, Any]] = []
        try:
            rule = dict(config.get("rule") or {})
            timeout_ms = int(config.get("timeout_ms") or 600_000)
            auto_resume_otp = bool(config.get("auto_resume_otp", True))
            report_path = str(config.get("report_path") or "").strip()
            approved_set = {str(x) for x in (config.get("approved_keys") or [])}
            approved_row_nums = {int(x) for x in (config.get("approved_row_numbers") or [])}
            approved_entries = config.get("approved_entries") or []
            approved_page_keys = {
                (int(e.get("page") or 1), str(e.get("row_key") or ""))
                for e in approved_entries
                if isinstance(e, dict) and e.get("row_key")
            }
            approved_page_rows = {
                (int(e.get("page") or 1), int(e.get("row_number") or 0))
                for e in approved_entries
                if isinstance(e, dict) and e.get("row_number")
            }

            action_mode = str(rule.get("action_mode") or "match_and_submit")
            need_match = action_mode != "action_only" and bool(rule.get("dropdown_selector"))
            table_sel = str(rule.get("table_selector") or "").strip()
            cb_sel = str(rule.get("checkbox_selector") or "").strip()
            cb_action = str(rule.get("checkbox_action") or "check")
            dd_sel = str(rule.get("dropdown_selector") or "").strip()
            dd_search_sel = str(rule.get("dropdown_search_selector") or "").strip()
            input_sel = str(rule.get("input_selector") or "").strip()
            input_mode = str(rule.get("input_value_mode") or "matched_id")
            input_const = str(rule.get("input_constant") or "")
            extra_actions: list[dict[str, Any]] = [
                a for a in (rule.get("extra_actions") or [])
                if isinstance(a, dict) and a.get("enabled") is not False and str(a.get("selector") or "").strip()
            ]
            submit_sel = str(rule.get("submit_selector") or "").strip()
            cache_dd = bool(rule.get("cache_dropdown", True))
            skip_checked = bool(rule.get("skip_if_checked", False))
            skip_ambiguous = bool(rule.get("skip_ambiguous", True))
            wait_cb_ms = int(rule.get("wait_after_checkbox_ms") or 350)
            wait_sub_ms = int(rule.get("wait_after_submit_ms") or 800)

            id_col = str(rule.get("id_column") or "").strip()
            primary_col = str(rule.get("primary_column") or "").strip()
            secondary_col = str(rule.get("secondary_column") or "").strip()
            status_col = str(rule.get("status_column") or "").strip()
            use_secondary = bool(rule.get("use_secondary", bool(secondary_col)))
            threshold = float(rule.get("threshold") or 90.0)
            min_gap = float(rule.get("min_gap") or 3.0)
            p_weight = float(rule.get("primary_weight") or 60.0)
            s_weight = float(rule.get("secondary_weight") or 40.0)
            delimiter = str(rule.get("delimiter") or "auto")
            id_idx = int(rule.get("id_index") or 0)
            p_idx = int(rule.get("primary_index") or 1)
            s_idx = int(rule.get("secondary_index") or 2)
            pag_next_sel = str(rule.get("pagination_next_selector") or "").strip()
            pag_mode = str(rule.get("pagination_mode") or "").strip().lower()
            if pag_mode not in ("none", "next", "load_more", "scroll"):
                pag_mode = "next" if pag_next_sel else "none"
            if pag_mode in ("next", "load_more") and not pag_next_sel:
                pag_mode = "none"
            raw_max_pages = int(rule.get("max_pages") if rule.get("max_pages") is not None else 1)
            # 0 means Unlimited (auto-stop when Next/Load More disappears, disables, or stops changing rows)
            is_unlimited_pages = (pag_mode != "none") and (raw_max_pages <= 0)
            max_pages = 100000 if is_unlimited_pages else (max(1, raw_max_pages) if pag_mode != "none" else 1)
            highlight_rows = bool(rule.get("highlight_rows", True))
            custom_js_before = str(rule.get("custom_js_before") or "").strip()
            custom_js_after = str(rule.get("custom_js_after") or "").strip()

            # Optional Excel/JSON Lookup / Filter file index (O(1) dict + Hindi/English normalized key!)
            lookup_mode = str(rule.get("lookup_mode") or "off").strip().lower()
            lookup_rows: list[dict[str, Any]] = config.get("lookup_rows") or []
            lookup_file_key_col = str(rule.get("lookup_key_column") or "").strip()
            if not lookup_file_key_col and lookup_rows and isinstance(lookup_rows[0], dict):
                lookup_file_key_col = str(next(iter(lookup_rows[0].keys()), "")).strip()
            lookup_page_col = str(rule.get("lookup_page_column") or "").strip() or id_col or primary_col
            lookup_value_col = str(rule.get("lookup_value_column") or "").strip()
            lookup_bundle: dict[str, Any] = {
                "loaded": bool(lookup_rows),
                "mode": lookup_mode,
                "page_column": lookup_page_col,
                "key_column": lookup_file_key_col,
                "value_column": lookup_value_col,
                "columns": list(lookup_rows[0].keys()) if (lookup_rows and isinstance(lookup_rows[0], dict)) else [],
                "rows": lookup_rows,
            }
            lookup_map: dict[str, dict[str, Any]] = {}
            if lookup_mode != "off" and lookup_rows and lookup_file_key_col:
                for lr in lookup_rows:
                    if not isinstance(lr, dict):
                        continue
                    raw_k = str(lr.get(lookup_file_key_col, "") or "").strip()
                    if not raw_k:
                        continue
                    lookup_map[raw_k.lower()] = lr
                    nk = normalize_name(raw_k)
                    if nk:
                        lookup_map.setdefault(nk, lr)
                self._log(
                    f"Loaded {len(lookup_rows)} lookup row(s) from Excel/JSON (mode={lookup_mode}, key='{lookup_file_key_col}').",
                    "info",
                )

            page = self._worker.get_page()
            # Optional Tampermonkey-style pre-run JS hook (browser sandbox only)
            if custom_js_before:
                try:
                    self.run_custom_js(custom_js_before, lookup_bundle)
                    self._log("Executed optional Pre-Run JS hook.", "info")
                except Exception as js_exc:
                    self._log(f"Pre-Run JS hook warning: {js_exc}", "warn")
            if not table_sel:
                insp = self.inspect_table("")
                if not insp.get("found"):
                    raise RuntimeError(insp.get("error") or "No table found. Open the website and click 'Detect Table'.")
                table_sel = insp["selector"]
                self._log(f"Auto-detected table: {table_sel} ({insp.get('row_count', 0)} rows)", "info")

            if mode == "dry_run":
                self.clear_cache()

            mode_label = {
                "dry_run": "Dry-Run Preview",
                "live": "Live Auto-Run",
                "test_one": "Test 1 Row",
                "submit_approved": "Submitting Approved Rows",
            }.get(mode, mode)
            self._status("RUNNING", f"{mode_label} — Starting...")
            self._log(f"Started {mode_label} | threshold={threshold:.0f}% | cache={cache_dd} | table={table_sel}", "info")

            total_estimated = 0
            acted_count = 0
            seen_append_keys: set[str] = set()
            prev_page_sig = ""
            no_new_rounds = 0
            pages_visited = 0
            start_url = ""
            try:
                start_url = page.url or ""
            except Exception:
                start_url = ""

            def _table_sig(rlist: list[dict[str, Any]]) -> str:
                if not rlist:
                    return "0:"
                def _rk(rr: dict[str, Any]) -> str:
                    cs = rr.get("cells") or {}
                    return "|".join(str(cs.get(k) or "")[:40] for k in list(cs.keys())[:3])
                return f"{len(rlist)}:{_rk(rlist[0])}->{_rk(rlist[-1])}"

            for page_num in range(1, max_pages + 1):
                if self._stop_event.is_set() or self._wait_if_paused(auto_resume_otp):
                    break
                if self._check_otp_guard(auto_resume_otp):
                    break

                frame = self._find_table_frame(page, table_sel)
                tdata = frame.evaluate(READ_TABLE_ROWS_JS, table_sel)
                if not isinstance(tdata, dict) or not tdata.get("found"):
                    raise RuntimeError(f"Table '{table_sel}' not found on page {page_num}.")
                rows: list[dict[str, Any]] = tdata.get("rows") or []
                cur_table_sig = _table_sig(rows)
                if page_num > 1 and pag_mode == "next" and cur_table_sig == prev_page_sig:
                    self._log("Page content unchanged after Next click — reached last page safely.", "info")
                    break
                prev_page_sig = cur_table_sig
                pages_visited = page_num
                total_estimated += len(rows) if pag_mode != "load_more" and pag_mode != "scroll" else max(0, len(rows) - len(seen_append_keys))
                self._log(
                    f"Page {page_num}: found {len(rows)} row(s) (mode={pag_mode}, {'unlimited' if is_unlimited_pages else f'max {max_pages}'}).",
                    "info",
                )

                # Reset cache only if URL changed significantly
                page_sig = f"{page.url}|{table_sel}"
                if cache_dd and self._cached_sig != page_sig:
                    self._cached_options = []
                    self._cached_sig = page_sig

                new_in_append_pass = 0
                for row in rows:
                    if self._stop_event.is_set() or self._wait_if_paused(auto_resume_otp):
                        break
                    if self._check_otp_guard(auto_resume_otp):
                        break

                    row_num = int(row["row_number"])
                    cells = row.get("cells") or {}
                    row_key = _safe_match_field(cells, id_col) if id_col else f"p{page_num}_r{row_num}"
                    # For Load More / Infinite Scroll, skip rows already handled in earlier passes
                    if pag_mode in ("load_more", "scroll"):
                        dedupe_key = (
                            f"id:{_safe_match_field(cells, id_col)}"
                            if id_col and _safe_match_field(cells, id_col)
                            else f"sig:{row_num}:{'|'.join(str(v)[:32] for v in list(cells.values())[:3])}"
                        )
                        if dedupe_key in seen_append_keys:
                            continue
                        seen_append_keys.add(dedupe_key)
                        new_in_append_pass += 1
                    primary_val = _safe_match_field(cells, primary_col)
                    secondary_val = _safe_match_field(cells, secondary_col) if use_secondary else ""
                    page_status = _safe_match_field(cells, status_col) if status_col else ""

                    # For submit_approved mode, execute only checked approved rows (page-scoped when available)
                    if mode == "submit_approved":
                        if approved_page_keys or approved_page_rows:
                            is_approved = ((page_num, row_key) in approved_page_keys) or ((page_num, row_num) in approved_page_rows)
                        else:
                            is_approved = (row_key in approved_set) or (row_num in approved_row_nums)
                        if not is_approved:
                            continue

                    entry: dict[str, Any] = {
                        "page": page_num,
                        "row_number": row_num,
                        "row_key": row_key,
                        "primary": primary_val,
                        "secondary": secondary_val,
                        "page_status": page_status,
                        "decision": "PENDING",
                        "score": 0.0,
                        "primary_score": 0.0,
                        "secondary_score": 0.0,
                        "gap": 0.0,
                        "matched_id": "",
                        "matched_text": "",
                        "reason": "",
                        "approved": False,
                        "timestamp": datetime.now().strftime("%H:%M:%S"),
                    }

                    try:
                        # 1. Pre-check: skip already checked checkbox?
                        if skip_checked and row.get("checkbox_checked") and mode != "submit_approved":
                            entry["decision"] = "SKIPPED_CHECKED"
                            entry["reason"] = "Checkbox is already checked."
                            results.append(entry)
                            self._emit_progress(results, total_estimated, f"Row {row_num} skipped (already checked)")
                            continue

                        # 1b. Optional Excel / JSON Lookup / Filter File Check
                        lookup_row: dict[str, Any] | None = None
                        lookup_val = ""
                        if lookup_mode != "off" and lookup_map:
                            page_lk = _safe_match_field(cells, lookup_page_col) if lookup_page_col else row_key
                            lk_raw = str(page_lk or "").strip().lower()
                            lookup_row = lookup_map.get(lk_raw) or lookup_map.get(normalize_name(page_lk))
                            if lookup_row is not None and lookup_value_col:
                                lookup_val = str(lookup_row.get(lookup_value_col, "") or "").strip()

                            if lookup_mode == "allow_list" and lookup_row is None:
                                entry["decision"] = "SKIPPED_FILE"
                                entry["reason"] = f"'{page_lk}' not found in uploaded Excel/JSON allow-list."
                                self._highlight_row(self._get_row_locator(frame, table_sel, int(row["dom_index"])), entry["decision"], highlight_rows)
                                results.append(entry)
                                self._emit_progress(results, total_estimated, f"Row {row_num} skipped (not in file)")
                                continue
                            if lookup_mode == "block_list" and lookup_row is not None:
                                entry["decision"] = "SKIPPED_FILE"
                                entry["reason"] = f"'{page_lk}' matched uploaded Excel/JSON block-list."
                                self._highlight_row(self._get_row_locator(frame, table_sel, int(row["dom_index"])), entry["decision"], highlight_rows)
                                results.append(entry)
                                self._emit_progress(results, total_estimated, f"Row {row_num} skipped (block-list)")
                                continue

                        # 2. Pre-conditions (IF/THEN/ELSE visual rules + optional pre-match formula)
                        cond_ok, cond_reason = self._check_pre_conditions(rule, row, lookup_row=lookup_row, lookup_val=lookup_val)
                        if not cond_ok:
                            entry["decision"] = "SKIPPED_CONDITION"
                            entry["reason"] = cond_reason
                            results.append(entry)
                            self._emit_progress(results, total_estimated, f"Row {row_num} skipped (rule)")
                            continue

                        # If formula doesn't reference match variables, check it early (saves time!)
                        raw_expr = str(rule.get("expr_condition") or "").strip()
                        expr_uses_match = any(
                            tok in raw_expr.lower()
                            for tok in ("score", "gap", "matched", "ambiguous", "primary_score", "secondary_score")
                        )
                        if raw_expr and not expr_uses_match:
                            ex_ok, ex_reason = self._eval_custom_expr(rule, row, primary_val, secondary_val, page_status, row_key, None, lookup_row=lookup_row, lookup_val=lookup_val)
                            if not ex_ok:
                                entry["decision"] = "SKIPPED_CONDITION"
                                entry["reason"] = ex_reason
                                self._highlight_row(self._get_row_locator(frame, table_sel, int(row["dom_index"])), entry["decision"], highlight_rows)
                                results.append(entry)
                                self._emit_progress(results, total_estimated, f"Row {row_num} skipped (formula)")
                                continue

                        # Optional Tampermonkey-style per-row JS hook (return false / "skip" to skip row)
                        custom_js_row = str(rule.get("custom_js_row") or "").strip()
                        if custom_js_row:
                            try:
                                rloc_js = self._get_row_locator(frame, table_sel, int(row["dom_index"]))
                                js_ret = rloc_js.evaluate(
                                    f"""(rowEl, info) => {{
                                        {custom_js_row}
                                    }}""",
                                    {
                                        "row": row_num,
                                        "id": row_key,
                                        "primary": primary_val,
                                        "secondary": secondary_val,
                                        "status": page_status,
                                        "cells": cells,
                                        "in_file": lookup_row is not None,
                                        "lookup_value": lookup_val,
                                        "lookup_row": lookup_row,
                                    },
                                )
                                if js_ret is False or str(js_ret or "").strip().lower() == "skip":
                                    entry["decision"] = "SKIPPED_JS"
                                    entry["reason"] = "Skipped by custom per-row JS hook."
                                    self._highlight_row(rloc_js, entry["decision"], highlight_rows)
                                    results.append(entry)
                                    self._emit_progress(results, total_estimated, f"Row {row_num} skipped (JS hook)")
                                    continue
                            except Exception as js_row_exc:
                                self._log(f"Row {row_num} custom JS warning: {js_row_exc}", "warn")

                        # Re-fetch fresh row locator on every iteration (safe against ASP.NET UpdatePanel redraws!)
                        row_loc = self._get_row_locator(frame, table_sel, int(row["dom_index"]))

                        # 3. Checkbox step (open/unlock dropdown in ASP.NET pages!)
                        if cb_sel and (mode != "dry_run" or (need_match and not self._cached_options)):
                            self._ensure_checkbox(row_loc, cb_sel, cb_action, wait_cb_ms)
                            # Re-resolve after possible ASP.NET partial postback
                            row_loc = self._get_row_locator(frame, table_sel, int(row["dom_index"]))

                        # 4. Dropdown Matching Step (Hindi <-> English 90% Fuzzy + Panchayat Cache!)
                        match_res: dict[str, Any] | None = None
                        if need_match:
                            options: list[dict[str, Any]]
                            if cache_dd and self._cached_options:
                                options = self._cached_options
                            else:
                                # Ensure checkbox checked if dry-run first row needs dropdown options
                                if cb_sel and mode == "dry_run":
                                    self._ensure_checkbox(row_loc, cb_sel, "check", wait_cb_ms)
                                    row_loc = self._get_row_locator(frame, table_sel, int(row["dom_index"]))
                                options = self._read_dropdown_options(
                                    frame=frame,
                                    page=page,
                                    row_loc=row_loc,
                                    dropdown_selector=dd_sel,
                                    search_selector=dd_search_sel,
                                    wait_ms=min(timeout_ms, 10_000),
                                    delimiter=delimiter,
                                    id_idx=id_idx,
                                    p_idx=p_idx,
                                    s_idx=s_idx,
                                )
                                if cache_dd and options:
                                    self._cached_options = options
                                    self._log(f"Cached {len(options)} dropdown option(s) for Panchayat (10x faster reuse!).", "success")

                            match_res = match_best_option(
                                primary_query=primary_val,
                                secondary_query=secondary_val,
                                options=options,
                                threshold=threshold,
                                min_gap=min_gap if skip_ambiguous else 0.0,
                                primary_weight=p_weight,
                                secondary_weight=s_weight,
                                delimiter=delimiter,
                                id_index=id_idx,
                                primary_index=p_idx,
                                secondary_index=s_idx,
                                use_secondary=use_secondary,
                            )
                            entry["score"] = match_res["score"]
                            entry["primary_score"] = match_res["primary_score"]
                            entry["secondary_score"] = match_res["secondary_score"]
                            entry["gap"] = match_res["gap"]
                            parsed = match_res.get("parsed") or {}
                            opt = match_res.get("option") or {}
                            entry["matched_id"] = str(parsed.get("id") or "")
                            entry["matched_text"] = str(opt.get("text") or "")

                            # Post-match conditions (e.g. Score % visual rules + formula using score/gap/matched)
                            post_ok, post_reason = self._check_post_match_conditions(rule, row, match_res)
                            if not post_ok:
                                entry["decision"] = "SKIPPED_CONDITION"
                                entry["reason"] = post_reason
                                self._highlight_row(row_loc, entry["decision"], highlight_rows)
                                results.append(entry)
                                self._emit_progress(results, total_estimated, f"Row {row_num} skipped (score rule)")
                                continue
                            if raw_expr and expr_uses_match:
                                ex_ok, ex_reason = self._eval_custom_expr(rule, row, primary_val, secondary_val, page_status, row_key, match_res, lookup_row=lookup_row, lookup_val=lookup_val)
                                if not ex_ok:
                                    entry["decision"] = "SKIPPED_CONDITION"
                                    entry["reason"] = ex_reason
                                    self._highlight_row(row_loc, entry["decision"], highlight_rows)
                                    results.append(entry)
                                    self._emit_progress(results, total_estimated, f"Row {row_num} skipped (formula)")
                                    continue

                            if not match_res["matched"]:
                                entry["decision"] = match_res["status"]  # LOW_SCORE / AMBIGUOUS / NO_OPTIONS / NO_QUERY
                                entry["reason"] = match_res["reason"]
                                results.append(entry)
                                self._emit_progress(results, total_estimated, f"Row {row_num}: {entry['decision']}")
                                continue

                            if mode == "dry_run":
                                entry["decision"] = "DRY_RUN_MATCH"
                                entry["approved"] = True
                                entry["reason"] = match_res["reason"]
                                self._highlight_row(row_loc, entry["decision"], highlight_rows)
                                results.append(entry)
                                self._emit_progress(results, total_estimated, f"Row {row_num}: {entry['score']:.1f}% match")
                                continue

                            # LIVE / TEST_ONE / SUBMIT_APPROVED: Select matched option!
                            self._select_dropdown_option(
                                frame=frame,
                                page=page,
                                row_loc=row_loc,
                                dropdown_selector=dd_sel,
                                search_selector=dd_search_sel,
                                option=opt,
                                timeout_ms=timeout_ms,
                            )
                            time.sleep(0.18)
                        elif mode == "dry_run":
                            entry["decision"] = "DRY_RUN_MATCH"
                            entry["approved"] = True
                            ext_txt = f" + {len(extra_actions)} extra field(s)" if extra_actions else ""
                            entry["reason"] = f"Condition passed (action-only rule{ext_txt})."
                            results.append(entry)
                            self._emit_progress(results, total_estimated, f"Row {row_num}: rule matched")
                            continue

                        # 5. Optional Fill Input inside row
                        if input_sel:
                            inp_loc = self._find_in_row(row_loc, input_sel)
                            if inp_loc is not None:
                                fill_val = input_const
                                if input_mode == "matched_id":
                                    fill_val = entry["matched_id"] or entry["matched_text"]
                                elif input_mode == "matched_text":
                                    fill_val = entry["matched_text"]
                                elif input_mode == "lookup_value":
                                    fill_val = lookup_val
                                elif input_mode == "primary":
                                    fill_val = primary_val
                                inp_loc.fill(fill_val, timeout=5000)
                                inp_loc.dispatch_event("change")

                        # 5b. Unlimited Extra Row Fields (3+ checkboxes, inputs, dropdowns, clicks!)
                        extra_done = 0
                        if extra_actions:
                            extra_done = self._run_extra_row_actions(
                                page=page,
                                row_loc=row_loc,
                                extra_actions=extra_actions,
                                row_num=row_num,
                                entry=entry,
                                cells=cells,
                                lookup_row=lookup_row,
                                lookup_val=lookup_val,
                                primary_val=primary_val,
                            )

                        # 6. Optional Submit / Action button click inside row (never click Submit in match_only mode!)
                        if submit_sel and action_mode != "match_only":
                            sub_loc = self._find_in_row(row_loc, submit_sel)
                            if sub_loc is None:
                                raise RuntimeError(f"Submit/Action button not found in row {row_num}.")
                            sub_loc.scroll_into_view_if_needed(timeout=4000)
                            sub_loc.click(timeout=6000)
                            self._wait_row_postback(frame, table_sel, row_key, page_status, wait_sub_ms, timeout_ms)
                            entry["decision"] = "SUBMITTED"
                            entry["reason"] = (
                                f"Submitted ({match_res['score']:.1f}% match)" if match_res else "Action clicked (condition passed)."
                            )
                        else:
                            entry["decision"] = "DONE"
                            entry["reason"] = (
                                f"Selected ({match_res['score']:.1f}% match)" if match_res else "Checkbox updated (condition passed)."
                            )

                        acted_count += 1
                        self._highlight_row(row_loc, entry["decision"], highlight_rows)
                        results.append(entry)
                        self._log(f"Row {row_num} ({primary_val}): {entry['decision']} — {entry['reason']}", "success")
                        self._emit_progress(results, total_estimated, f"Row {row_num}: {entry['decision']}")

                        if mode == "test_one":
                            self._log("Test 1 Row finished cleanly! Review the browser & table preview.", "success")
                            break

                    except Exception as row_exc:
                        entry["decision"] = "ERROR"
                        entry["reason"] = str(row_exc)[:180]
                        results.append(entry)
                        self._log(f"Row {row_num} ({primary_val}) error: {row_exc}", "error")
                        self._emit_progress(results, total_estimated, f"Row {row_num} error")
                        if mode == "test_one":
                            break

                if mode == "test_one" and acted_count > 0:
                    break
                if self._stop_event.is_set():
                    break

                # Optional Pagination: Next Page / Load More / Infinite Scroll (iframe + main page safe!)
                if page_num < max_pages and pag_mode != "none":
                    if pag_mode in ("next", "load_more") and pag_next_sel:
                        try:
                            nxt = None
                            try:
                                f_loc = frame.locator(pag_next_sel)
                                for i in range(min(f_loc.count(), 5)):
                                    cand = f_loc.nth(i)
                                    if cand.is_visible():
                                        nxt = cand
                                        break
                            except Exception:
                                nxt = None
                            if nxt is None:
                                nxt = self._worker.find_visible_locator(page, pag_next_sel)
                            if nxt is None:
                                self._log(
                                    f"No {'Load More' if pag_mode == 'load_more' else 'Next Page'} button visible — finished all pages.",
                                    "info",
                                )
                                break
                            disabled = nxt.evaluate(
                                "el => !!el.disabled || el.getAttribute('aria-disabled') === 'true' || el.classList.contains('disabled')"
                            )
                            if disabled:
                                self._log(
                                    f"{'Load More' if pag_mode == 'load_more' else 'Next Page'} button disabled — reached last page.",
                                    "info",
                                )
                                break
                            before_sig = prev_page_sig
                            before_cnt = len(rows)
                            nxt.scroll_into_view_if_needed(timeout=4000)
                            nxt.click(timeout=6000)
                            # Wait smartly until table updates (up to 10s, interruptible) instead of blind sleep
                            changed = False
                            deadline = time.monotonic() + 10.0
                            while time.monotonic() < deadline and not self._stop_event.is_set():
                                self._sleep_interruptible(0.45)
                                try:
                                    chk = frame.evaluate(READ_TABLE_ROWS_JS, table_sel)
                                    c_rows = chk.get("rows") or [] if isinstance(chk, dict) else []
                                    if pag_mode == "load_more":
                                        if len(c_rows) > before_cnt:
                                            changed = True
                                            break
                                    elif _table_sig(c_rows) != before_sig:
                                        changed = True
                                        break
                                except Exception:
                                    pass
                            if pag_mode == "next" and changed:
                                self.clear_cache()  # page might change Panchayat/table
                            if not changed:
                                no_new_rounds += 1
                                if no_new_rounds >= 2:
                                    self._log("No new rows loaded after pagination click — stopping safely.", "info")
                                    break
                            else:
                                no_new_rounds = 0
                        except Exception as exc:
                            self._log(f"Pagination stopped: {exc}", "warn")
                            break
                    elif pag_mode == "scroll":
                        try:
                            before_cnt = len(rows)
                            if page_num > 1 and new_in_append_pass == 0:
                                no_new_rounds += 1
                                if no_new_rounds >= 2:
                                    self._log("Infinite scroll reached bottom (no new rows) — finished.", "info")
                                    break
                            else:
                                no_new_rounds = 0
                            scroll_js = """(sel) => {
                                    const t = sel ? document.querySelector(sel) : null;
                                    let p = t ? t.parentElement : null;
                                    while (p && p !== document.body) {
                                        const st = getComputedStyle(p);
                                        if ((st.overflowY === 'auto' || st.overflowY === 'scroll') && p.scrollHeight > p.clientHeight + 20) {
                                            p.scrollTop = p.scrollHeight;
                                            break;
                                        }
                                        p = p.parentElement;
                                    }
                                    window.scrollTo(0, document.body.scrollHeight);
                                }"""
                            try:
                                frame.evaluate(scroll_js, table_sel)
                            except Exception:
                                pass
                            if frame != page.main_frame:
                                page.evaluate(scroll_js, "")
                            # Wait up to 6s for newly scrolled rows to appear
                            loaded = False
                            deadline = time.monotonic() + 6.0
                            while time.monotonic() < deadline and not self._stop_event.is_set():
                                self._sleep_interruptible(0.5)
                                try:
                                    chk = frame.evaluate(READ_TABLE_ROWS_JS, table_sel)
                                    if isinstance(chk, dict) and len(chk.get("rows") or []) > before_cnt:
                                        loaded = True
                                        break
                                except Exception:
                                    pass
                            if not loaded:
                                no_new_rounds += 1
                                if no_new_rounds >= 2:
                                    self._log("Infinite scroll finished — no more rows loaded.", "info")
                                    break
                        except Exception as exc:
                            self._log(f"Scroll pagination stopped: {exc}", "warn")
                            break

            # Optional Tampermonkey-style post-run JS hook
            if custom_js_after and not self._stop_event.is_set():
                try:
                    self.run_custom_js(custom_js_after, lookup_bundle)
                    self._log("Executed optional Post-Run JS hook.", "info")
                except Exception as js_exc:
                    self._log(f"Post-Run JS hook warning: {js_exc}", "warn")

            saved_report = self._export_report_if_set(report_path, results)
            if saved_report:
                self._log(f"Audit Excel report saved: {saved_report}", "success")

            final_state = "STOPPED" if self._stop_event.is_set() else "COMPLETED"
            summary = {
                "total": len(results),
                "matched": sum(1 for r in results if r["decision"] in ("DRY_RUN_MATCH", "SUBMITTED", "DONE")),
                "submitted": sum(1 for r in results if r["decision"] in ("SUBMITTED", "DONE")),
                "skipped": sum(1 for r in results if r["decision"] not in ("DRY_RUN_MATCH", "SUBMITTED", "DONE")),
                "report_path": saved_report,
                "mode": mode,
                "cached_options_count": len(self._cached_options),
                "pages_visited": pages_visited,
                "start_url": start_url,
                "pag_mode": pag_mode,
            }
            self._status(
                final_state,
                f"{mode_label} finished — {summary['matched']} matched / {summary['submitted']} submitted / {summary['skipped']} skipped",
            )
            self._emit({"type": "rules_done", "summary": summary, "rows": results})

        except Exception as exc:
            self._log(f"Table Rules error: {exc}", "error")
            self._status("ERROR", str(exc))
            self._emit({"type": "rules_done", "error": str(exc), "rows": results})
        finally:
            self._running = False
            set_keep_awake(False)
