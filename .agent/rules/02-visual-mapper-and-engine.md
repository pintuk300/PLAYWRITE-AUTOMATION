# Rule 02: Dynamic AutoFill Engine, Visual Picker & Full Undo/Cancel Safety

## 1. 100% Universal & Dynamic Input + Wrong-File Removal
- Must work on **ANY website URL**, **ANY JSON or Excel (`.xlsx`) filename**, and **ANY column/field structure** without code changes.
- **JSON & Excel Support:** Auto-detect top-level list `[ {...} ]` or nested list key in JSON; read active sheet (plus sheet selector if multi-sheet) in Excel with Row 1 as dynamic headers.
- **Wrong File Remove / Replace:** Instant **Remove File (`X`)** and **Replace File** buttons beside the loaded file badge. Removing immediately wipes in-RAM rows, resets counters to 0, clears stale bindings, and lets the user upload the right file without restarting.
- **Selective Field Mapping:** Fill **ONLY** fields explicitly mapped by the user. Ignore all unmapped JSON/Excel columns and all unmapped website inputs.

## 2. Visual Click-to-Map Picker + Full Undo/Redo & Real-World Form Accuracy
- **Browser & URL Reset:** Include **Open Browser** + **Change URL / Reset Session** button so a wrong URL can be corrected cleanly without restarting the `.exe`.
- **Click-to-Map Overlay (`picker_script.py`):**
  - Hover highlights target in neon cyan + live tag badge (`<input>`, `<select>`, `<button>`).
  - Clicking captures a resilient Codegen-priority locator (`data-testid` -> stable `#id` -> `name` -> `aria-label`/`placeholder` -> `<label>` -> shortest unique CSS path, iframe & Shadow DOM safe) without triggering form submit.
  - **Cancel Active Pick:** Pressing **`Esc`** or clicking the floating **"Cancel Pick"** pill exits pick mode with zero change.
- **Mistake-Proof Controls (BOTH AutoFill & Scraper Modes):**
  1. **30-Step Undo / Redo (`Ctrl+Z` / `Ctrl+Y` + toolbar buttons)** covering every pick, re-pick, rename, type change, clear, or Clear All.
  2. **1-Click Re-Pick & Clear (`X`)** per field, Submit, Next, or Success slot.
  3. **Visual Flash-Verify (Eye Icon):** Scrolls to and flashes the mapped element(s) in emerald green for 1.5s on the live webpage.
  4. **Preset Safety:** `.map.json` stores ONLY selectors + field names (zero data), warns on column mismatch, and offers 1-click **Unload Preset**.
- **100% Form-Fill Accuracy Handlers (`automation_engine.py`):**
  - **Cascading Dependent Dropdowns:** When filling a `<select>`, wait patiently for AJAX-populated `<option>` text/value to appear (up to server-wait timeout) before selecting; fallback cleanly to type-and-Enter for Select2/custom JS dropdowns.
  - **All Input Types:** Support `text`, `textarea`, `select`, `checkbox`, `radio`, `date` (auto-normalize ISO/DD-MM-YYYY), `file` (`set_input_files`), and `click`. Dispatch `input`/`change`/`blur` events so React/Angular/Vue state always updates.

## 3. Atomic Completed Write-Back, Unmark & Zero-Trace Privacy
- Track completion via reserved key/column `_autofill_status` = `"completed"`.
- **Duplicate Skip:** On load, skip already-`"completed"` rows and show Total / Already Completed / Pending counts.
- **Atomic Save & Unmark:** Write `"completed"` via temp file + `os.replace()` ONLY after post-submit verification succeeds. Provide **Unmark Last Row** (when paused/stopped) for false-positive recovery.
- **Zero-Trace Privacy:** Keep rows in RAM + ephemeral temp profile (`tempfile.mkdtemp(prefix="afp_")`). Wipe RAM and delete temp folder on exit (`atexit`), window close, or **New Job / Reset All**.

