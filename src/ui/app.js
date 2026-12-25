/* AutoFillPro Universal v4 — Clean ES6 Bridge + 30-Step Undo/Redo Stack */
(() => {
  'use strict';

  const MAX_HISTORY = 30;
  const $ = (id) => document.getElementById(id);

  const ICON_FILE = `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>`;
  const ICON_PICK = `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="7"/><line x1="12" y1="2" x2="12" y2="5"/><line x1="12" y1="19" x2="12" y2="22"/><line x1="2" y1="12" x2="5" y2="12"/><line x1="19" y1="12" x2="22" y2="12"/><circle cx="12" cy="12" r="1.5" fill="currentColor"/></svg>`;
  const ICON_EYE = `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>`;
  const ICON_CLOSE = `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`;

  const escapeHtml = (s) =>
    String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');

  const formatDuration = (sec) => {
    const s = Math.max(0, Math.floor(sec || 0));
    if (s === 0) return '--:--';
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    if (h > 0) return `${h}h ${String(m).padStart(2, '0')}m`;
    return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
  };

  const formatClock = (sec) => {
    const s = Math.max(0, Math.floor(sec || 0));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    if (h > 0) return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
    return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
  };

  // Live 1-second ticking timers for Total Elapsed Time & Remaining ETA
  let afTimerHandle = null;
  let afRunStartMs = 0;
  let afAccumulatedMs = 0;
  let afEtaBaseSec = 0;
  let afEtaUpdatedMs = 0;
  let afHasEta = false;

  const getElapsedSec = () => (afAccumulatedMs + (afRunStartMs ? Date.now() - afRunStartMs : 0)) / 1000;

  const stopAfTimer = (resetAll = false) => {
    if (afTimerHandle) { clearInterval(afTimerHandle); afTimerHandle = null; }
    if (afRunStartMs > 0) { afAccumulatedMs += Date.now() - afRunStartMs; afRunStartMs = 0; }
    if (resetAll) {
      afAccumulatedMs = 0; afEtaBaseSec = 0; afEtaUpdatedMs = 0; afHasEta = false;
      $('afKpiElapsed').textContent = 'Elapsed: 00:00';
      $('afElapsedInline').textContent = 'Time: 00:00';
      $('afKpiEta').textContent = '00:00';
      const lbl = $('afTimerLabel');
      if (lbl) lbl.textContent = 'Live Clock / ETA';
    }
  };

  const renderAfClockTick = () => {
    const elapsedSec = getElapsedSec();
    const clock = formatClock(elapsedSec);
    $('afElapsedInline').textContent = `Time: ${clock}`;
    const lbl = $('afTimerLabel');
    if (afHasEta) {
      const sinceEta = (Date.now() - afEtaUpdatedMs) / 1000;
      const remaining = Math.max(0, Math.round(afEtaBaseSec - sinceEta));
      if (remaining > 0) {
        if (lbl) lbl.textContent = 'Time Remaining / ETA';
        $('afKpiEta').textContent = formatDuration(remaining);
        $('afKpiElapsed').textContent = `Elapsed: ${clock}`;
        return;
      }
      // Last row running slightly past average ETA — keep live clock ticking!
      if (lbl) lbl.textContent = 'Live Clock (Running)';
      $('afKpiEta').textContent = clock;
      $('afKpiElapsed').textContent = 'Finishing current row…';
      return;
    }
    if (lbl) lbl.textContent = 'Live Clock (Running)';
    $('afKpiEta').textContent = clock;
    $('afKpiElapsed').textContent = 'Calculating ETA…';
  };

  const startAfTimer = (fresh = false) => {
    if (fresh) { afAccumulatedMs = 0; afHasEta = false; afEtaBaseSec = 0; }
    if (afRunStartMs === 0) afRunStartMs = Date.now();
    renderAfClockTick();
    if (afTimerHandle) return;
    afTimerHandle = setInterval(renderAfClockTick, 500);
  };

  const setCardStateClass = (el, stateCls) => {
    if (!el) return;
    el.classList.remove('state-running', 'state-paused', 'state-stopped', 'state-completed');
    if (stateCls && stateCls !== 'idle') el.classList.add(`state-${stateCls}`);
  };

  const setStateChip = (chipId, textId, stateCls, label) => {
    const chip = $(chipId);
    const txt = $(textId);
    if (!chip || !txt) return;
    chip.className = `state-chip ${stateCls || 'idle'}`;
    txt.textContent = label;
  };

  const applyAfVisualState = (rawState) => {
    const s = String(rawState || 'READY').toUpperCase();
    let cls = 'idle';
    let chipTxt = 'IDLE';
    let completedTxt = 'READY';
    if (s === 'RUNNING' || s === 'SLOW_SERVER_WAIT' || s === 'AUTO_RECOVERING') {
      cls = 'running';
      chipTxt = s === 'RUNNING' ? 'LIVE' : (s === 'AUTO_RECOVERING' ? 'RETRY' : 'WAIT');
      completedTxt = 'LIVE';
    } else if (s === 'PAUSED' || s === 'PAUSED_OTP') {
      cls = 'paused';
      chipTxt = s === 'PAUSED_OTP' ? 'OTP' : 'PAUSED';
      completedTxt = 'PAUSED';
    } else if (s === 'STOPPED' || s === 'ERROR' || s === 'PAUSED_ERROR') {
      cls = 'stopped';
      chipTxt = s === 'STOPPED' ? 'STOPPED' : 'ERROR';
      completedTxt = chipTxt;
    } else if (s === 'COMPLETED') {
      cls = 'completed';
      chipTxt = 'DONE ✓';
      completedTxt = 'DONE ✓';
    }

    setCardStateClass($('afCompletedCard'), cls);
    setCardStateClass($('afTimerCard'), cls);
    setCardStateClass($('afRunCard'), cls);
    setCardStateClass($('afProgressBar'), cls);
    setStateChip('afTimerChip', 'afTimerChipText', cls, chipTxt);
    setStateChip('afCompletedChip', 'afCompletedChipText', cls, completedTxt);

    const lbl = $('afTimerLabel');
    const clock = formatClock(getElapsedSec());
    if (s === 'COMPLETED') {
      if (lbl) lbl.textContent = 'Total Time Taken';
      $('afKpiEta').textContent = clock;
      $('afKpiElapsed').textContent = 'Completed successfully';
    } else if (s === 'STOPPED') {
      if (lbl) lbl.textContent = 'Stopped At';
      $('afKpiEta').textContent = clock;
      $('afKpiElapsed').textContent = 'Stopped by user';
    } else if (s === 'ERROR' || s === 'PAUSED_ERROR') {
      if (lbl) lbl.textContent = 'Stopped (Error)';
      $('afKpiEta').textContent = clock;
      $('afKpiElapsed').textContent = 'Check issue card below';
    } else if (s === 'PAUSED' || s === 'PAUSED_OTP') {
      if (lbl) lbl.textContent = 'Paused Clock';
      $('afKpiEta').textContent = clock;
      $('afKpiElapsed').textContent = s === 'PAUSED_OTP' ? 'Waiting for OTP / CAPTCHA' : 'Paused by user';
    } else if (s === 'READY' && afAccumulatedMs === 0) {
      if (lbl) lbl.textContent = 'Live Clock / ETA';
      $('afKpiEta').textContent = '00:00';
      $('afKpiElapsed').textContent = 'Elapsed: 00:00';
    }
  };

  const applyScVisualState = (rawState) => {
    const s = String(rawState || 'READY').toUpperCase();
    let cls = 'idle';
    let chipTxt = 'IDLE';
    if (s === 'RUNNING' || s === 'AUTO_RECOVERING') { cls = 'running'; chipTxt = 'LIVE'; }
    else if (s === 'PAUSED' || s === 'PAUSED_OTP') { cls = 'paused'; chipTxt = s === 'PAUSED_OTP' ? 'OTP' : 'PAUSED'; }
    else if (s === 'STOPPED' || s === 'ERROR') { cls = 'stopped'; chipTxt = s === 'STOPPED' ? 'STOPPED' : 'ERROR'; }
    else if (s === 'COMPLETED') { cls = 'completed'; chipTxt = 'DONE ✓'; }
    setCardStateClass($('scTimerCard'), cls);
    setCardStateClass($('scStatusCard'), cls);
    setStateChip('scTimerChip', 'scTimerChipText', cls, chipTxt);
  };

  let scTimerHandle = null;
  let scRunStartMs = 0;
  let scAccumulatedMs = 0;
  let scLastRps = 0;

  const stopScTimer = (resetAll = false) => {
    if (scTimerHandle) { clearInterval(scTimerHandle); scTimerHandle = null; }
    if (scRunStartMs > 0) { scAccumulatedMs += Date.now() - scRunStartMs; scRunStartMs = 0; }
    if (resetAll) {
      scAccumulatedMs = 0; scLastRps = 0;
      $('scKpiElapsed').textContent = '00:00';
    }
  };

  const startScTimer = (fresh = false) => {
    if (fresh) { scAccumulatedMs = 0; scLastRps = 0; }
    if (scRunStartMs === 0) scRunStartMs = Date.now();
    if (scTimerHandle) return;
    scTimerHandle = setInterval(() => {
      const elapsedSec = (scAccumulatedMs + (scRunStartMs ? Date.now() - scRunStartMs : 0)) / 1000;
      const clock = formatClock(elapsedSec);
      $('scKpiElapsed').textContent = scLastRps > 0 ? `${clock} (${scLastRps}/s)` : clock;
    }, 500);
  };

  const api = () => {
    if (window.pywebview && window.pywebview.api) return window.pywebview.api;
    toast('Backend not connected! Please open dist\\AutoFillPro-Universal.exe instead of index.html.', 'error');
    return null;
  };

  const toast = (msg, kind = 'info') => {
    const el = document.createElement('div');
    el.className = `toast ${kind}`;
    el.textContent = msg;
    $('toastStack').appendChild(el);
    setTimeout(() => el.remove(), 3600);
  };

  const deepClone = (obj) => JSON.parse(JSON.stringify(obj));

  // ---------- Global State ----------
  let activeMode = 'autofill'; // 'autofill' | 'scraper'
  let pickingActive = false;
  let activePickSlotId = '';
  let pickQueue = []; // [{ mode, label, slotId, prevSelector, isRepick }]
  let pickQueueIdx = 0;
  let pickQueueTotal = 0;
  let pickQueueActive = false;

  const afState = {
    summary: { loaded: false, file_name: '', file_path: '', sheets: [], sheet_name: '', columns: [], sample_row: {}, total: 0, completed: 0, failed: 0, pending: 0 },
    mapping: {
      fields: {}, // colName -> { selector, action_type, step }
      wizard_steps: [], // [{ id, label, next_selector }] — N items means N Next buttons + Final Submit (N+1 total steps)
      save_mode: 'submit', // 'submit' | 'autosave'
      submit_selector: '',
      next_selector: '',
      success_selector: '',
    },
    presetName: '',
    undo: [],
    redo: [],
    running: false,
    paused: false,
    lastIssue: null,
    lastRunTestOne: false,
  };

  const scState = {
    config: {
      scrape_mode: 'list', // 'list' | 'table' | 'api'
      columns: [], // [{ id, name, selector, extract_type, count }]
      table_selector: '',
      table_headers: [],
      selected_table_columns: [],
      api_id: 0,
      api_url: '',
      api_headers: [],
      selected_api_columns: [],
      pagination_mode: 'single',
      next_selector: '',
      load_more_selector: '',
      max_pages: 0,
    },
    apis: [],
    presetName: '',
    lastOutputPath: '',
    undo: [],
    redo: [],
    running: false,
    paused: false,
  };

  // ---------- History Helpers (30 steps) ----------
  const pushAfHistory = () => {
    afState.undo.push(deepClone(afState.mapping));
    if (afState.undo.length > MAX_HISTORY) afState.undo.shift();
    afState.redo = [];
    updateHistoryButtons();
  };

  const pushScHistory = () => {
    scState.undo.push(deepClone(scState.config));
    if (scState.undo.length > MAX_HISTORY) scState.undo.shift();
    scState.redo = [];
    updateHistoryButtons();
  };

  const updateHistoryButtons = () => {
    $('afUndoBtn').disabled = afState.undo.length === 0;
    $('afRedoBtn').disabled = afState.redo.length === 0;
    $('scUndoBtn').disabled = scState.undo.length === 0;
    $('scRedoBtn').disabled = scState.redo.length === 0;
  };

  const undoAf = () => {
    if (!afState.undo.length) return;
    afState.redo.push(deepClone(afState.mapping));
    afState.mapping = afState.undo.pop();
    renderAfMapping();
    updateHistoryButtons();
    toast('Undo applied', 'info');
  };

  const redoAf = () => {
    if (!afState.redo.length) return;
    afState.undo.push(deepClone(afState.mapping));
    afState.mapping = afState.redo.pop();
    renderAfMapping();
    updateHistoryButtons();
    toast('Redo applied', 'info');
  };

  const undoSc = () => {
    if (!scState.undo.length) return;
    scState.redo.push(deepClone(scState.config));
    scState.config = scState.undo.pop();
    renderScSelection();
    updateHistoryButtons();
    toast('Undo applied', 'info');
  };

  const redoSc = () => {
    if (!scState.redo.length) return;
    scState.undo.push(deepClone(scState.config));
    scState.config = scState.redo.pop();
    renderScSelection();
    updateHistoryButtons();
    toast('Redo applied', 'info');
  };

  // ---------- Mode & Tab Switching ----------
  const switchMode = (mode) => {
    activeMode = mode;
    $('autofillView').hidden = mode !== 'autofill';
    $('scraperView').hidden = mode !== 'scraper';
    $('rulesView').hidden = mode !== 'rules';
    $('modeAutofillBtn').classList.toggle('active', mode === 'autofill');
    $('modeScraperBtn').classList.toggle('active', mode === 'scraper');
    $('modeRulesBtn').classList.toggle('active', mode === 'rules');
    $('modeAutofillBtn').setAttribute('aria-selected', String(mode === 'autofill'));
    $('modeScraperBtn').setAttribute('aria-selected', String(mode === 'scraper'));
    $('modeRulesBtn').setAttribute('aria-selected', String(mode === 'rules'));
  };

  const switchTrTab = (tab) => {
    document.querySelectorAll('[data-tr-tab]').forEach((b) => b.classList.toggle('active', b.dataset.trTab === tab));
    ['setup', 'rules', 'run'].forEach((t) => $(`tr-tab-${t}`).classList.toggle('active', t === tab));
  };

  const switchAfTab = (tab) => {
    document.querySelectorAll('[data-af-tab]').forEach((b) => b.classList.toggle('active', b.dataset.afTab === tab));
    ['setup', 'map', 'run'].forEach((t) => $(`af-tab-${t}`).classList.toggle('active', t === tab));
  };

  const switchScTab = (tab) => {
    document.querySelectorAll('[data-sc-tab]').forEach((b) => b.classList.toggle('active', b.dataset.scTab === tab));
    ['source', 'select', 'run'].forEach((t) => $(`sc-tab-${t}`).classList.toggle('active', t === tab));
  };

  const setBrowserStatus = (live, text) => {
    const el = $('browserStateBadge');
    el.classList.toggle('live', live);
    $('browserStateText').textContent = text;
  };

  const addLog = (msg, level = 'info') => {
    const box = $('afLogBox');
    const div = document.createElement('div');
    const ts = new Date().toLocaleTimeString();
    div.className = `log-line ${level}`;
    div.textContent = `[${ts}] ${msg}`;
    box.appendChild(div);
    while (box.children.length > 250) box.removeChild(box.firstChild);
    box.scrollTop = box.scrollHeight;
  };

  const setStatusPill = (elId, state) => {
    const el = $(elId);
    const map = {
      READY: ['ready', 'READY'],
      RUNNING: ['running', 'RUNNING'],
      SLOW_SERVER_WAIT: ['slow', 'SLOW SERVER WAIT'],
      AUTO_RECOVERING: ['recover', 'AUTO-RECOVERING'],
      PAUSED: ['paused', 'PAUSED'],
      PAUSED_OTP: ['paused', 'PAUSED: OTP/CAPTCHA'],
      PAUSED_ERROR: ['error', 'PAUSED: ERROR'],
      COMPLETED: ['completed', 'COMPLETED'],
      STOPPED: ['ready', 'STOPPED'],
      ERROR: ['error', 'ERROR'],
    };
    const [cls, label] = map[state] || ['ready', state || 'READY'];
    el.className = `status-pill ${cls}`;
    el.textContent = label;
  };

  // ---------- AutoFill Rendering ----------
  const renderAfSummary = () => {
    const s = afState.summary;
    $('afFileBadge').hidden = !s.loaded;
    $('afDropzone').hidden = s.loaded;
    $('afFileName').textContent = s.file_name || '';
    $('afFilePath').textContent = s.file_path || '';

    const hasSheets = s.loaded && s.sheets && s.sheets.length > 1;
    $('afSheetRow').hidden = !hasSheets;
    if (hasSheets) {
      $('afSheetSelect').innerHTML = s.sheets
        .map((sh) => `<option value="${escapeHtml(sh)}" ${sh === s.sheet_name ? 'selected' : ''}>${escapeHtml(sh)}</option>`)
        .join('');
    }

    const failedCount = Number(s.failed || 0);
    $('afSetupTotal').textContent = String(s.total || 0);
    $('afSetupCompleted').textContent = String(s.completed || 0);
    $('afSetupPending').textContent = String(s.pending || 0);
    $('afSetupFailed').textContent = String(failedCount);
    $('afKpiTotal').textContent = String(s.total || 0);
    $('afKpiCompleted').textContent = String(s.completed || 0);
    $('afKpiRemaining').textContent = String(s.pending || 0);
    const failedSub = $('afKpiFailedSub');
    failedSub.textContent = `Failed: ${failedCount}`;
    failedSub.classList.toggle('has-failed', failedCount > 0);
    $('afRetryFailedBtn').textContent = `Retry Failed (${failedCount})`;
    const pct = s.total > 0 ? ((s.completed / s.total) * 100).toFixed(1) : '0.0';
    $('afProgressPct').textContent = `${pct}%`;
    $('afProgressBar').style.width = `${pct}%`;

    // Prominent Duplicate / Already-Completed / Failed Guard Notice
    const n1 = $('afDataNotice');
    const n2 = $('afRunDuplicateNotice');
    let msg = '';
    let cls = 'notice-banner';
    if (s.loaded && s.total > 0 && s.pending === 0 && failedCount === 0) {
      msg = `STOPPED (Already Entered): All ${s.completed} / ${s.total} rows in "${s.file_name}" are already marked completed. Nothing will be re-entered.`;
      cls = 'notice-banner danger';
    } else if (s.loaded && s.pending === 0 && failedCount > 0) {
      msg = `${failedCount} failed row(s) found (${s.completed} completed will stay skipped). Click "Retry Failed (${failedCount})" in Step 3 to retry only failed rows.`;
      cls = 'notice-banner warn';
    } else if (s.loaded && (s.completed > 0 || failedCount > 0) && s.pending > 0) {
      const fPart = failedCount > 0 ? ` ${failedCount} failed (use Retry Failed later).` : '';
      msg = `Duplicate Skip Active: ${s.completed} row(s) already completed will be skipped automatically. Only ${s.pending} pending row(s) will be entered.${fPart}`;
      cls = 'notice-banner warn';
    }
    [n1, n2].forEach((el) => {
      if (!el) return;
      el.hidden = !msg;
      el.className = cls;
      el.textContent = msg;
    });

    if (!afState.running) {
      const blocked = s.loaded && s.total > 0 && s.pending === 0;
      $('afStartAllBtn').disabled = blocked;
      $('afTestOneBtn').disabled = blocked;
      $('afRetryFailedBtn').disabled = !(s.loaded && failedCount > 0);
    }
    renderAfPreflight();
  };

  const getAfDuplicateSelectors = () => {
    const counts = {};
    const add = (sel) => {
      const s = String(sel || '').trim();
      if (!s) return;
      counts[s] = (counts[s] || 0) + 1;
    };
    Object.values(afState.mapping.fields || {}).forEach((m) => m && add(m.selector));
    ['submit_selector', 'next_selector', 'success_selector'].forEach((k) => add(afState.mapping[k]));
    return new Set(Object.keys(counts).filter((s) => counts[s] > 1));
  };

  const getWizardSteps = () => Array.isArray(afState.mapping.wizard_steps) ? afState.mapping.wizard_steps : [];
  const getTotalSteps = () => getWizardSteps().length + 1;

  const isSvgSelector = (sel) => />\s*(path|svg|g|circle|rect|line|polyline|polygon|use)(\b|[.:#[])/i.test(String(sel || ''));

  const renderAfWizard = () => {
    const list = $('afWizardList');
    const chip = $('afWizardCountChip');
    const hint = $('afWizardHint');
    const flowBar = $('afWizardFlowBar');
    const qpBtn = $('afWizardQuickPickBtn');
    const qpLbl = $('afWizardQuickPickLabel');
    if (!list || !chip) return;

    const steps = getWizardSteps();
    const total = steps.length + 1;

    // Sync Quick Setup preset chips
    document.querySelectorAll('.wiz-preset-btn').forEach((btn) => {
      const n = Number(btn.dataset.wizSteps || 1);
      btn.classList.toggle('active', n === total);
    });

    if (!steps.length) {
      chip.textContent = '1 step (Simple Form)';
      if (hint) {
        hint.innerHTML = 'Single-page form? Keep <strong>Simple (1)</strong>. For multi-page forms with Next buttons before Submit, click a preset above or <strong>+ Add Next Step</strong>.';
      }
      if (flowBar) { flowBar.hidden = true; flowBar.innerHTML = ''; }
      if (qpBtn) qpBtn.hidden = true;
      list.innerHTML = '';
      return;
    }

    const missingNextCount = steps.filter((w) => !String(w.next_selector || '').trim()).length;
    chip.textContent = `${total} steps (${steps.length} Next + Submit)`;
    if (hint) {
      hint.innerHTML = 'Assign each field above to its <strong>Step</strong>, pick each step\'s <strong>Next Button</strong> below (reusing the same button selector is supported!), then pick the <strong>Final Submit Button</strong>.';
    }
    if (qpBtn && qpLbl) {
      qpBtn.hidden = false;
      const needSubmit = afState.mapping.save_mode !== 'autosave' && !afState.mapping.submit_selector;
      const qTotal = missingNextCount + (needSubmit ? 1 : 0);
      qpLbl.textContent = qTotal > 0 ? `Quick Pick (${qTotal})` : 'Re-Pick Flow';
    }

    const fieldSelToCol = {};
    const stepCounts = {};
    Object.entries(afState.mapping.fields || {}).forEach(([col, v]) => {
      if (v && v.selector) {
        fieldSelToCol[v.selector] = col;
        const st = Math.max(1, Math.min(total, Number(v.step || 1)));
        stepCounts[st] = (stepCounts[st] || 0) + 1;
      }
    });

    // Count shared Next selectors so we can show a reassuring "Shared Next" pill
    const nextSelFreq = {};
    steps.forEach((w) => {
      const s = String(w.next_selector || '').trim();
      if (s) nextSelFreq[s] = (nextSelFreq[s] || 0) + 1;
    });

    // Horizontal mini visual flow strip
    if (flowBar) {
      flowBar.hidden = false;
      const nodes = [];
      steps.forEach((ws, idx) => {
        const sn = idx + 1;
        const sel = String(ws.next_selector || '').trim();
        const dup = sel && fieldSelToCol[sel];
        const cls = dup ? 'err' : (sel ? 'ok' : 'warn');
        const lbl = ws.label || `Step ${sn}`;
        nodes.push(`<button type="button" class="flow-node ${cls}" data-flow-focus="${sn}" title="Jump to ${escapeHtml(lbl)}"><span class="flow-dot"></span><span>${sn}. ${escapeHtml(lbl)}</span></button>`);
        nodes.push(`<span class="flow-arrow" aria-hidden="true">&rarr;</span>`);
      });
      const submitOn = afState.mapping.save_mode !== 'autosave';
      const hasSub = !!afState.mapping.submit_selector;
      const fCls = !submitOn ? 'ok' : (hasSub ? 'ok' : 'warn');
      nodes.push(`<button type="button" class="flow-node ${fCls}" data-flow-focus="final"><span class="flow-dot"></span><span>${total}. ${submitOn ? 'Submit' : 'Auto-Save'}</span></button>`);
      flowBar.innerHTML = nodes.join('');
    }

    const parts = [];
    steps.forEach((ws, idx) => {
      const stepNum = idx + 1;
      const sel = String(ws.next_selector || '').trim();
      const label = ws.label || `Step ${stepNum}`;
      const slotId = `af_step_next:${stepNum}`;
      const isPickingThis = pickingActive && activePickSlotId === slotId;
      const dupField = sel && fieldSelToCol[sel] ? fieldSelToCol[sel] : '';
      const isShared = sel && nextSelFreq[sel] > 1 && !dupField;
      const fCount = stepCounts[stepNum] || 0;
      parts.push(`
        <div class="wizard-row ${sel && !dupField ? 'mapped' : ''} ${!sel ? 'missing' : ''} ${dupField ? 'duplicate' : ''} ${isPickingThis ? 'picking' : ''}" id="afWizRow_${stepNum}">
          <span class="wizard-badge" title="Step ${stepNum}">${stepNum}</span>
          <input type="text" class="input input-sm af-step-label" data-step-idx="${idx}" value="${escapeHtml(label)}" placeholder="Step ${stepNum}" aria-label="Step ${stepNum} name" />
          <span class="wizard-meta-pill">${fCount} field${fCount === 1 ? '' : 's'}</span>
          <div class="locator-pill ${sel ? '' : 'empty'}" title="${escapeHtml(sel || 'Pick Next button for this step')}">
            <span class="locator-text">${sel ? escapeHtml(sel) : `Click "Pick Next" for ${escapeHtml(label)}`}</span>
            ${dupField ? `<span class="warn-pill danger">Same as ${escapeHtml(dupField)}</span>` : ''}
            ${isShared ? `<span class="info-pill-shared" title="Same Next selector reused across steps">Shared Next</span>` : ''}
          </div>
          <div class="row-actions">
            <button type="button" class="btn btn-xs ${isPickingThis ? 'btn-danger' : 'btn-primary'} af-step-pick" data-step-num="${stepNum}" data-label="${escapeHtml(label)} Next Button">${ICON_PICK}<span>${isPickingThis ? 'Cancel' : (sel ? 'Re-Pick Next' : 'Pick Next')}</span></button>
            <button type="button" class="btn btn-xs btn-secondary btn-icon af-flash-btn" data-sel="${escapeHtml(sel)}" ${sel ? '' : 'disabled'} title="Flash Verify Next Button" aria-label="Flash verify ${escapeHtml(label)} Next button">${ICON_EYE}</button>
            <button type="button" class="btn btn-xs btn-danger-ghost btn-icon af-step-del" data-step-idx="${idx}" title="Remove Step ${stepNum}" aria-label="Remove Step ${stepNum}">${ICON_CLOSE}</button>
          </div>
        </div>
        <div class="wizard-connector" aria-hidden="true">
          <span class="wizard-connector-line"></span>
          <span>Click Next &rarr; ${stepNum + 1 === total ? `Step ${total} (Final Submit)` : escapeHtml(steps[stepNum]?.label || `Step ${stepNum + 1}`)}</span>
        </div>
      `);
    });

    const finalCount = stepCounts[total] || 0;
    const submitOn = afState.mapping.save_mode !== 'autosave';
    const submitReady = !submitOn || !!afState.mapping.submit_selector;
    const submitStatus = !submitOn
      ? 'OFF (Auto-Save)'
      : (afState.mapping.submit_selector ? 'Submit Ready' : 'Pick Submit below');
    parts.push(`
      <div class="wizard-final-row ${submitReady ? 'ready' : ''}" id="afWizRow_final">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <span class="wizard-badge">Step ${total} (Final)</span>
          <span>${finalCount} field${finalCount === 1 ? '' : 's'} &rarr; <strong>${submitStatus}</strong></span>
        </div>
        <button type="button" class="btn btn-xs ${submitReady ? 'btn-secondary' : 'btn-primary'}" data-flow-pick-submit="1">${ICON_PICK}<span>${afState.mapping.submit_selector ? 'Re-Pick Final Submit' : 'Pick Final Submit'}</span></button>
      </div>
    `);

    list.innerHTML = parts.join('');
  };

  const renderAfMapping = () => {
    const cols = afState.summary.columns || [];
    const sample = afState.summary.sample_row || {};
    const list = $('afFieldList');
    const dupSet = getAfDuplicateSelectors();
    const totalSteps = getTotalSteps();
    const showStepSelect = totalSteps > 1;
    const wizardSteps = getWizardSteps();

    let mappedCount = 0;
    if (!cols.length) {
      list.innerHTML = `<div class="empty-state">${ICON_FILE}<span>Load a JSON or Excel file in Step 1 to see your dynamic columns here.</span></div>`;
    } else {
      list.innerHTML = cols
        .map((col, idx) => {
          const m = afState.mapping.fields[col] || { selector: '', action_type: 'text', step: 1 };
          if (m.selector) mappedCount++;
          const curStep = Math.max(1, Math.min(totalSteps, Number(m.step || 1)));
          const sampleVal = sample[col] !== undefined && sample[col] !== '' ? String(sample[col]).slice(0, 60) : '(empty)';
          const act = m.action_type || 'text';
          const safeCol = escapeHtml(col);
          const slotId = `af_col:${col}`;
          const isPickingThis = pickingActive && activePickSlotId === slotId;
          const isDup = m.selector && dupSet.has(m.selector);
          const isSvg = m.selector && isSvgSelector(m.selector);
          const warnHtml = [
            isDup ? `<span class="warn-pill" title="Multiple fields point to the exact same element — Re-Pick to fix">Duplicate</span>` : '',
            isSvg ? `<span class="warn-pill" title="Selector points to an SVG icon element — Re-Pick the real input/button">SVG</span>` : '',
          ].join('');
          const stepSelectHtml = showStepSelect
            ? `<select class="input input-sm step-select af-field-step" data-col="${safeCol}" aria-label="Form step for ${safeCol}">
                 ${Array.from({ length: totalSteps }, (_, si) => {
                   const sn = si + 1;
                   const lbl = sn < totalSteps ? (wizardSteps[si]?.label || `Step ${sn}`) : `Final (${sn})`;
                   return `<option value="${sn}" ${curStep === sn ? 'selected' : ''}>${escapeHtml(lbl)}</option>`;
                 }).join('')}
               </select>`
            : '';
          return `
            <div class="map-row ${showStepSelect ? 'has-steps' : ''} ${m.selector ? 'mapped' : ''} ${isPickingThis ? 'picking' : ''} ${isDup ? 'duplicate' : ''}" data-col-idx="${idx}">
              <div class="col-info">
                <span class="col-name" title="${safeCol}">${safeCol}</span>
                <span class="col-sample" title="Row 1: ${escapeHtml(sampleVal)}">Row 1: ${escapeHtml(sampleVal)}</span>
              </div>
              <select class="input input-sm af-action-select" data-col="${safeCol}" aria-label="Action type for ${safeCol}">
                ${['text', 'textarea', 'select', 'checkbox', 'radio', 'date', 'file', 'click']
                  .map((t) => `<option value="${t}" ${act === t ? 'selected' : ''}>${t}</option>`)
                  .join('')}
              </select>
              ${stepSelectHtml}
              <div class="locator-pill ${m.selector ? '' : 'empty'}" title="${escapeHtml(m.selector || 'Not mapped')}">
                <span class="locator-text">${m.selector ? escapeHtml(m.selector) : 'Not mapped (ignored)'}</span>
                ${warnHtml}
              </div>
              <div class="row-actions">
                <button type="button" class="btn btn-xs ${isPickingThis ? 'btn-danger' : 'btn-primary'} af-pick-btn" data-col="${safeCol}">${ICON_PICK}<span>${isPickingThis ? 'Cancel' : (m.selector ? 'Re-Pick' : 'Pick')}</span></button>
                <button type="button" class="btn btn-xs btn-secondary btn-icon af-flash-btn" data-sel="${escapeHtml(m.selector)}" ${m.selector ? '' : 'disabled'} title="Flash Verify" aria-label="Flash verify ${safeCol}">${ICON_EYE}</button>
                <button type="button" class="btn btn-xs btn-danger-ghost btn-icon af-clear-col-btn" data-col="${safeCol}" ${m.selector ? '' : 'disabled'} title="Clear mapping" aria-label="Clear mapping for ${safeCol}">${ICON_CLOSE}</button>
              </div>
            </div>`;
        })
        .join('');
    }
    $('afMappedCountChip').textContent = `${mappedCount} mapped`;

    const quickBtn = $('afQuickPickBtn');
    const quickLbl = $('afQuickPickLabel');
    if (quickBtn && quickLbl) {
      const unmappedCount = cols.length - mappedCount;
      quickBtn.disabled = !cols.length;
      if (pickQueueActive && pickingActive) {
        quickLbl.textContent = 'Stop Quick Pick';
        quickBtn.classList.remove('btn-primary');
        quickBtn.classList.add('btn-danger');
      } else {
        quickBtn.classList.add('btn-primary');
        quickBtn.classList.remove('btn-danger');
        if (!cols.length) quickLbl.textContent = 'Quick Pick All';
        else if (unmappedCount > 0) quickLbl.textContent = `Quick Pick (${unmappedCount})`;
        else quickLbl.textContent = 'Quick Re-Pick All';
      }
    }

    const presetBadge = $('afPresetBadge');
    presetBadge.hidden = !afState.presetName;
    $('afUnloadPresetBtn').hidden = !afState.presetName;
    if (afState.presetName) presetBadge.textContent = `Preset: ${afState.presetName}`;

    // Special Slots
    const submitEnabled = afState.mapping.save_mode !== 'autosave';
    const fieldSelToCol = {};
    Object.entries(afState.mapping.fields || {}).forEach(([col, v]) => {
      if (v && v.selector) fieldSelToCol[v.selector] = col;
    });

    const slots = [
      {
        key: 'submit_selector',
        label: getWizardSteps().length ? `Final Submit Button (Step ${getTotalSteps()})` : 'Submit Button',
        hint: submitEnabled
          ? 'Required — click Pick/Re-Pick for the website\'s Submit button.'
          : 'Turned OFF (Auto-Save mode) — checked safely on Start.',
      },
      { key: 'next_selector', label: 'After-Submit Reset (Optional)', hint: 'Clicked AFTER Submit to open a fresh form for next row.' },
      { key: 'success_selector', label: 'Success Indicator (Optional)', hint: 'Confirms row saved before marking.' },
    ];
    $('afSpecialSlots').innerHTML = slots
      .map((sl) => {
        const isSubmitSlot = sl.key === 'submit_selector';
        const sel = afState.mapping[sl.key] || '';
        const slotId = `af_slot:${sl.key}`;
        const isPickingThis = pickingActive && activePickSlotId === slotId;
        const dupFieldName = isSubmitSlot && sel && fieldSelToCol[sel] ? fieldSelToCol[sel] : '';
        const isDup = sel && dupSet.has(sel);
        const isOff = isSubmitSlot && !submitEnabled;
        const missingReq = isSubmitSlot && submitEnabled && !sel;
        const toggleHtml = isSubmitSlot
          ? `<label class="slot-switch" title="Turn ON for websites with a Submit button (default). Turn OFF only for Auto-Save websites.">
               <input type="checkbox" id="afSubmitToggle" ${submitEnabled ? 'checked' : ''} aria-label="Enable Submit Button" />
               <span class="switch-track"></span>
               <span class="switch-label ${submitEnabled ? 'on' : 'off'}">${submitEnabled ? 'ON' : 'OFF'}</span>
             </label>`
          : '';
        const badgeHtml = dupFieldName
          ? `<span class="warn-pill danger" title="Same selector as input field '${escapeHtml(dupFieldName)}' — Re-Pick the real Submit button!">Same as ${escapeHtml(dupFieldName)}</span>`
          : (isDup ? `<span class="warn-pill" title="Same element used elsewhere">Duplicate</span>` : '');
        const emptyTxt = isOff
          ? 'Off (Auto-Save — no submit click)'
          : (missingReq ? 'Not picked (required)' : 'Not picked');
        return `
          <div class="slot-card ${sel && !isOff && !dupFieldName ? 'mapped' : ''} ${isPickingThis ? 'picking' : ''} ${isDup || dupFieldName ? 'duplicate' : ''} ${missingReq ? 'missing-required' : ''} ${isOff ? 'submit-off' : ''}">
            <div class="slot-head">
              <div class="slot-title-row">
                <span class="slot-title">${sl.label}</span>
                ${toggleHtml}
              </div>
              <span class="slot-hint">${sl.hint}</span>
            </div>
            <div class="locator-pill ${sel && !isOff ? '' : 'empty'}" title="${escapeHtml(sel)}">
              <span class="locator-text">${sel && !isOff ? escapeHtml(sel) : (sel && isOff ? `Saved: ${escapeHtml(sel)} (OFF)` : emptyTxt)}</span>
              ${!isOff ? badgeHtml : ''}
            </div>
            <div class="row-actions">
              <button type="button" class="btn btn-xs ${isPickingThis ? 'btn-danger' : 'btn-primary'} af-slot-pick" data-slot="${sl.key}" data-label="${escapeHtml(sl.label)}">${ICON_PICK}<span>${isPickingThis ? 'Cancel' : (sel ? 'Re-Pick' : 'Pick')}</span></button>
              <button type="button" class="btn btn-xs btn-secondary btn-icon af-flash-btn" data-sel="${escapeHtml(sel)}" ${sel ? '' : 'disabled'} title="Flash Verify" aria-label="Preview ${escapeHtml(sl.label)}">${ICON_EYE}</button>
              <button type="button" class="btn btn-xs btn-danger-ghost btn-icon af-slot-clear" data-slot="${sl.key}" ${sel ? '' : 'disabled'} title="Remove ${escapeHtml(sl.label)}" aria-label="Remove ${escapeHtml(sl.label)}">${ICON_CLOSE}</button>
            </div>
          </div>`;
      })
      .join('');

    renderAfWizard();
    renderAfPreflight();
  };

  const renderAfPreflight = () => {
    const strip = $('afPreflightStrip');
    if (!strip) return;
    const s = afState.summary;
    const mappedEntries = Object.entries(afState.mapping.fields || {}).filter(([, v]) => v && v.selector);
    const mappedCount = mappedEntries.length;
    const saveMode = afState.mapping.save_mode === 'autosave' ? 'autosave' : 'submit';
    const hasSubmit = !!afState.mapping.submit_selector;
    const dupCount = getAfDuplicateSelectors().size;
    const svgCount = mappedEntries.filter(([, v]) => isSvgSelector(v.selector)).length;
    const wSteps = getWizardSteps();

    const pills = [];
    if (!s.loaded) pills.push(`<button type="button" class="pf-pill err" data-pf-action="setup">File: Not loaded</button>`);
    else if (s.pending > 0) pills.push(`<span class="pf-pill ok">File: ${s.pending} pending</span>`);
    else pills.push(`<span class="pf-pill warn">File: 0 pending</span>`);

    if (mappedCount > 0) pills.push(`<span class="pf-pill ok">Fields: ${mappedCount} mapped</span>`);
    else pills.push(`<button type="button" class="pf-pill err" data-pf-action="map">Fields: 0 mapped</button>`);

    if (wSteps.length > 0) {
      const missingIdx = wSteps.findIndex((w) => !String(w.next_selector || '').trim());
      if (missingIdx >= 0) {
        const sn = missingIdx + 1;
        const lbl = wSteps[missingIdx].label || `Step ${sn}`;
        pills.push(`<button type="button" class="pf-pill warn" data-pf-action="pick-step-next" data-step-num="${sn}">${escapeHtml(lbl)} Next: Missing</button>`);
      } else {
        pills.push(`<span class="pf-pill ok">Steps: ${wSteps.length + 1} (${wSteps.length} Next + Submit)</span>`);
      }
    }

    const submitSel = afState.mapping.submit_selector || '';
    const dupSubmitCol = submitSel
      ? Object.keys(afState.mapping.fields || {}).find((c) => afState.mapping.fields[c] && afState.mapping.fields[c].selector === submitSel)
      : '';
    if (saveMode === 'autosave') {
      pills.push(`<button type="button" class="pf-pill warn" data-pf-action="map" title="Checked safely against website on Start">Submit: OFF (Auto-Save)</button>`);
    } else if (dupSubmitCol) {
      pills.push(`<button type="button" class="pf-pill err" data-pf-action="pick-submit">Submit: Same as "${escapeHtml(dupSubmitCol)}" — Re-Pick</button>`);
    } else if (hasSubmit) {
      pills.push(`<span class="pf-pill ok">Submit: ON &amp; Ready</span>`);
    } else {
      pills.push(`<button type="button" class="pf-pill warn" data-pf-action="pick-submit">Submit: Missing — Click to Pick</button>`);
    }

    if (dupCount > 0) pills.push(`<button type="button" class="pf-pill warn" data-pf-action="map">${dupCount} Duplicate Selector${dupCount > 1 ? 's' : ''}</button>`);
    if (svgCount > 0) pills.push(`<button type="button" class="pf-pill warn" data-pf-action="map">${svgCount} SVG Selector${svgCount > 1 ? 's' : ''}</button>`);

    strip.innerHTML = pills.join('');
  };

  const renderAfIssue = (issue) => {
    afState.lastIssue = issue || null;
    const card = $('afIssueCard');
    if (!card) return;
    if (!issue) {
      card.hidden = true;
      return;
    }
    card.hidden = false;
    card.className = `issue-card ${issue.severity === 'warn' ? 'warn' : ''}`;
    $('afIssueTitle').textContent = issue.title || 'Issue detected';
    $('afIssueReason').textContent = issue.reason || '';
    $('afIssueHint').textContent = issue.fix_hint ? `Fix: ${issue.fix_hint}` : '';

    const actions = [];
    if (issue.kind === 'missing_submit') {
      actions.push(`<button type="button" class="btn btn-xs btn-primary" data-issue-act="pick-submit">Pick Submit Button</button>`);
      actions.push(`<button type="button" class="btn btn-xs btn-secondary" data-issue-act="set-autosave">Turn Submit OFF (Auto-Save)</button>`);
    } else if (issue.kind === 'submit_detected') {
      actions.push(`<button type="button" class="btn btn-xs btn-primary" data-issue-act="pick-submit">Pick Submit Button</button>`);
      actions.push(`<button type="button" class="btn btn-xs btn-emerald" data-issue-act="force-autosave">Run as Auto-Save Anyway</button>`);
    } else if (issue.kind === 'invalid_submit') {
      actions.push(`<button type="button" class="btn btn-xs btn-primary" data-issue-act="pick-submit">Re-Pick Submit Button</button>`);
      if (issue.selector) {
        actions.push(`<button type="button" class="btn btn-xs btn-secondary" data-issue-act="flash" data-sel="${escapeHtml(issue.selector)}">Flash Verify</button>`);
      }
    } else if (issue.slot && issue.slot.startsWith('step_next:')) {
      const sn = Number(issue.slot.split(':')[1] || 1);
      const lbl = issue.label || `Step ${sn} Next Button`;
      actions.push(`<button type="button" class="btn btn-xs btn-primary" data-issue-act="repick-step-next" data-step-num="${sn}" data-label="${escapeHtml(lbl)}">Pick ${escapeHtml(lbl)}</button>`);
      if (issue.selector) {
        actions.push(`<button type="button" class="btn btn-xs btn-secondary" data-issue-act="flash" data-sel="${escapeHtml(issue.selector)}">Flash Verify</button>`);
      }
    } else if (issue.column) {
      actions.push(`<button type="button" class="btn btn-xs btn-primary" data-issue-act="repick-col" data-col="${escapeHtml(issue.column)}">Re-Pick "${escapeHtml(issue.column)}"</button>`);
      if (issue.selector) {
        actions.push(`<button type="button" class="btn btn-xs btn-secondary" data-issue-act="flash" data-sel="${escapeHtml(issue.selector)}">Flash Verify</button>`);
      }
    } else if (issue.slot) {
      const lbl = issue.label || issue.slot;
      actions.push(`<button type="button" class="btn btn-xs btn-primary" data-issue-act="repick-slot" data-slot="${escapeHtml(issue.slot)}" data-label="${escapeHtml(lbl)}">Re-Pick ${escapeHtml(lbl)}</button>`);
      if (issue.slot === 'submit_selector') {
        actions.push(`<button type="button" class="btn btn-xs btn-emerald" data-issue-act="set-autosave">Use Auto-Save</button>`);
      }
      if (issue.selector) {
        actions.push(`<button type="button" class="btn btn-xs btn-secondary" data-issue-act="flash" data-sel="${escapeHtml(issue.selector)}">Flash Verify</button>`);
      }
    } else if (issue.kind === 'verify') {
      actions.push(`<button type="button" class="btn btn-xs btn-primary" data-issue-act="repick-slot" data-slot="success_selector" data-label="Success Indicator">Pick Success Indicator</button>`);
      actions.push(`<button type="button" class="btn btn-xs btn-secondary" data-issue-act="goto-map">Open Mapping</button>`);
    } else if (issue.kind === 'file') {
      actions.push(`<button type="button" class="btn btn-xs btn-primary" data-issue-act="goto-setup">Open Step 1</button>`);
    } else {
      actions.push(`<button type="button" class="btn btn-xs btn-secondary" data-issue-act="goto-map">Open Mapping</button>`);
    }
    actions.push(`<button type="button" class="btn btn-xs btn-secondary" data-issue-act="dismiss">Dismiss</button>`);
    $('afIssueActions').innerHTML = actions.join('');
  };

  // ---------- Scraper Rendering ----------
  const renderScSelection = () => {
    const c = scState.config;
    $('scActiveModeChip').textContent =
      c.scrape_mode === 'table' ? 'Table Grab Mode' : c.scrape_mode === 'api' ? 'API JSON Mode' : 'Repeating List Mode';

    // Table panel
    $('scTablePanel').hidden = !c.table_selector;
    if (c.table_selector) {
      $('scTableInfo').textContent = `Table selector: ${c.table_selector} — Uncheck any columns you want to exclude:`;
      $('scTableCols').innerHTML = c.table_headers
        .map((h) => {
          const checked = c.selected_table_columns.includes(h);
          return `<label class="chip-check"><input type="checkbox" class="sc-tbl-col" data-col="${escapeHtml(h)}" ${checked ? 'checked' : ''} /> <span>${escapeHtml(h)}</span></label>`;
        })
        .join('');
    }

    // API list
    $('scApiCount').textContent = String(scState.apis.length);
    const apiList = $('scApiList');
    if (!scState.apis.length) {
      apiList.innerHTML = `<div class="empty-state">No JSON array API responses captured yet.</div>`;
    } else {
      apiList.innerHTML = scState.apis
        .map(
          (a) => `
          <div class="api-item ${c.api_id === a.id && c.scrape_mode === 'api' ? 'selected' : ''}">
            <div style="min-width:0;flex:1;">
              <div class="api-url" title="${escapeHtml(a.url)}">${escapeHtml(a.url)}</div>
              <div class="api-meta">${a.count} records &bull; path: <code>${escapeHtml(a.json_path)}</code> &bull; ${escapeHtml(a.timestamp)}</div>
            </div>
            <button type="button" class="btn btn-xs btn-emerald sc-use-api" data-id="${a.id}">Use API</button>
          </div>`
        )
        .join('');
    }

    $('scApiSelectedPanel').hidden = !(c.scrape_mode === 'api' && c.api_id);
    if (c.scrape_mode === 'api' && c.api_id) {
      $('scApiSelectedInfo').textContent = `Selected API #${c.api_id}: ${c.api_url}`;
      $('scApiSelectedCols').innerHTML = c.api_headers
        .map((h) => {
          const checked = c.selected_api_columns.includes(h);
          return `<label class="chip-check"><input type="checkbox" class="sc-api-col" data-col="${escapeHtml(h)}" ${checked ? 'checked' : ''} /> <span>${escapeHtml(h)}</span></label>`;
        })
        .join('');
    }

    // Custom List Columns
    const colList = $('scColumnList');
    if (!c.columns.length) {
      colList.innerHTML = `<div class="empty-state"><span>Click <strong>+ Add Column</strong> to pick repeating cards, or use <strong>1-Click Grab Table</strong> / <strong>API JSON Sniffer</strong>.</span></div>`;
    } else {
      colList.innerHTML = c.columns
        .map(
          (col) => `
          <div class="map-row ${col.selector ? 'mapped' : ''}">
            <input type="text" class="input input-sm sc-col-name" data-id="${col.id}" value="${escapeHtml(col.name)}" placeholder="Column Name" />
            <select class="input input-sm sc-col-type" data-id="${col.id}">
              <option value="text" ${col.extract_type === 'text' ? 'selected' : ''}>Inner Text</option>
              <option value="link" ${col.extract_type === 'link' ? 'selected' : ''}>Link URL (href)</option>
              <option value="image" ${col.extract_type === 'image' ? 'selected' : ''}>Image URL (src)</option>
            </select>
            <div class="locator-pill ${col.selector ? '' : 'empty'}" title="${escapeHtml(col.selector)}">
              ${col.selector ? escapeHtml(col.selector) : 'Not picked yet'}
              ${col.count ? `<span class="match-count">${col.count} matched</span>` : ''}
            </div>
            <div class="row-actions">
              <button type="button" class="btn btn-xs btn-primary sc-col-pick" data-id="${col.id}">${ICON_PICK}<span>${col.selector ? 'Re-Pick' : 'Pick'}</span></button>
              <button type="button" class="btn btn-xs btn-secondary btn-icon af-flash-btn" data-sel="${escapeHtml(col.selector)}" ${col.selector ? '' : 'disabled'} title="Flash Verify" aria-label="Preview ${escapeHtml(col.name)}">${ICON_EYE}</button>
              <button type="button" class="btn btn-xs btn-danger-ghost btn-icon sc-col-del" data-id="${col.id}" title="Remove column" aria-label="Remove column ${escapeHtml(col.name)}">${ICON_CLOSE}</button>
            </div>
          </div>`
        )
        .join('');
    }

    // Pagination UI
    $('scPaginationMode').value = c.pagination_mode;
    $('scMaxPages').value = String(c.max_pages || 0);
    const pSlot = $('scPaginationSlot');
    if (c.pagination_mode === 'next' || c.pagination_mode === 'load_more') {
      const key = c.pagination_mode === 'next' ? 'next_selector' : 'load_more_selector';
      const label = c.pagination_mode === 'next' ? 'Next Page Button' : 'Load More Button';
      const sel = c[key] || '';
      pSlot.innerHTML = `
        <div class="slot-card ${sel ? 'mapped' : ''}">
          <div class="slot-head"><span class="slot-title">${label}</span></div>
          <div class="locator-pill ${sel ? '' : 'empty'}">${sel ? escapeHtml(sel) : 'Not picked'}</div>
          <div class="row-actions">
            <button type="button" class="btn btn-xs btn-primary sc-pag-pick" data-slot="${key}" data-label="${label}">${ICON_PICK}<span>${sel ? 'Re-Pick' : 'Pick'}</span></button>
            <button type="button" class="btn btn-xs btn-secondary btn-icon af-flash-btn" data-sel="${escapeHtml(sel)}" ${sel ? '' : 'disabled'} title="Flash Verify" aria-label="Preview ${label}">${ICON_EYE}</button>
            <button type="button" class="btn btn-xs btn-danger-ghost btn-icon sc-pag-clear" data-slot="${key}" ${sel ? '' : 'disabled'} title="Remove ${label}" aria-label="Remove ${label}">${ICON_CLOSE}</button>
          </div>
        </div>`;
    } else {
      pSlot.innerHTML = '';
    }

    const pBadge = $('scPresetBadge');
    pBadge.hidden = !scState.presetName;
    $('scUnloadPresetBtn').hidden = !scState.presetName;
    if (scState.presetName) pBadge.textContent = `Recipe: ${scState.presetName}`;
  };

  const renderPreviewTable = (headers, rows) => {
    const wrap = $('scPreviewWrap');
    if (!rows || !rows.length) {
      wrap.innerHTML = `<div class="empty-state">Scraped rows will appear here live.</div>`;
      return;
    }
    const cols = headers && headers.length ? headers : Object.keys(rows[0]);
    wrap.innerHTML = `
      <table class="preview-tbl">
        <thead><tr>${cols.map((h) => `<th>${escapeHtml(h)}</th>`).join('')}</tr></thead>
        <tbody>
          ${rows.map((r) => `<tr>${cols.map((h) => `<td title="${escapeHtml(r[h])}">${escapeHtml(r[h])}</td>`).join('')}</tr>`).join('')}
        </tbody>
      </table>`;
  };

  // ---------- Picker Trigger ----------
  const clearPickState = () => {
    pickingActive = false;
    activePickSlotId = '';
    pickQueue = [];
    pickQueueIdx = 0;
    pickQueueTotal = 0;
    pickQueueActive = false;
    $('pickActiveBanner').hidden = true;
    renderAfMapping();
  };

  const shouldFocusAppBack = () => {
    const el = $('afAutoFocusBack');
    return el ? !!el.checked : true;
  };

  const focusAppBackIfAllowed = () => {
    if (!shouldFocusAppBack()) return;
    const bridge = api();
    if (bridge && bridge.focus_app_window) {
      setTimeout(() => { bridge.focus_app_window(); }, 90);
    }
  };

  const startPick = async (mode, label, slotId, prevSelector = '', queueInfo = null, focusBrowser = true) => {
    const bridge = api();
    if (!bridge) return false;
    const res = await bridge.start_picker(mode, label, slotId, prevSelector, queueInfo, focusBrowser);
    if (!res.ok) {
      toast(res.error || 'Open Browser first before picking elements.', 'error');
      clearPickState();
      return false;
    }
    pickingActive = true;
    activePickSlotId = slotId;
    const prefix = queueInfo && queueInfo.total > 1 ? `[${queueInfo.index}/${queueInfo.total}] ` : '';
    const verb = queueInfo && queueInfo.is_repick ? 'Re-Picking' : 'Picking';
    $('pickActiveText').innerHTML = `${prefix}${verb} <strong>${escapeHtml(label)}</strong> in browser — <strong>1 click</strong> to map, <strong>Esc</strong> to cancel`;
    $('pickActiveBanner').hidden = false;
    if (slotId.startsWith('af_')) renderAfMapping();
    return true;
  };

  const cancelActivePick = async () => {
    const bridge = api();
    if (bridge) await bridge.cancel_picker();
    clearPickState();
  };

  const runNextQueuedPick = async (focusBrowser = false) => {
    if (!pickQueue.length) {
      const total = pickQueueTotal;
      clearPickState();
      if (total > 0) toast(`Quick Pick complete (${total} field${total > 1 ? 's' : ''})!`, 'success');
      focusAppBackIfAllowed();
      return;
    }
    const next = pickQueue.shift();
    pickQueueIdx++;
    pickQueueActive = true;
    const qInfo = {
      index: pickQueueIdx,
      total: pickQueueTotal,
      can_skip: true,
      is_repick: !!next.isRepick,
    };
    const ok = await startPick(next.mode, next.label, next.slotId, next.prevSelector || '', qInfo, focusBrowser);
    if (!ok) {
      clearPickState();
    }
  };

  const startAfQuickPick = async () => {
    if (pickQueueActive && pickingActive) {
      await cancelActivePick();
      toast('Quick Pick stopped', 'info');
      return;
    }
    const cols = afState.summary.columns || [];
    if (!cols.length) {
      toast('Load a JSON or Excel file first.', 'warn');
      return;
    }
    const unmapped = cols.filter((col) => !(afState.mapping.fields[col] && afState.mapping.fields[col].selector));
    const targetCols = unmapped.length > 0 ? unmapped : cols;
    pickQueue = targetCols.map((col) => {
      const prev = (afState.mapping.fields[col] && afState.mapping.fields[col].selector) || '';
      return {
        mode: 'single',
        label: col,
        slotId: `af_col:${col}`,
        prevSelector: prev,
        isRepick: !!prev,
      };
    });
    pickQueueIdx = 0;
    pickQueueTotal = pickQueue.length;
    pickQueueActive = true;
    await runNextQueuedPick(true);
  };

  // ---------- Backend Event Listener ----------
  window.__onBackendEvent = (ev) => {
    if (!ev || !ev.type) return;

    if (ev.type === 'log') {
      addLog(ev.message, ev.level || 'info');
      return;
    }

    if (ev.type === 'pick_result') {
      const r = ev.result || {};
      const wasQueue = pickQueueActive;

      if (r.status === 'cancelled') {
        clearPickState();
        toast(wasQueue ? 'Quick Pick stopped' : 'Pick cancelled (no change made)', 'info');
        focusAppBackIfAllowed();
        return;
      }

      if (r.status === 'skipped') {
        if (wasQueue) {
          toast('Skipped field — next field ready in browser', 'info');
          runNextQueuedPick(false);
        } else {
          clearPickState();
          focusAppBackIfAllowed();
        }
        return;
      }

      if (r.status !== 'picked') return;

      const slot = r.slot_id || '';
      let isAfSlot = false;
      if (slot.startsWith('af_col:')) {
        isAfSlot = true;
        const col = slot.slice('af_col:'.length);
        const prevStep = (afState.mapping.fields[col] && afState.mapping.fields[col].step) || 1;
        pushAfHistory();
        afState.mapping.fields[col] = {
          selector: r.selector,
          action_type: r.action_type || 'text',
          step: prevStep,
        };
        if (wasQueue) {
          toast(`Mapped "${col}" (${pickQueueIdx}/${pickQueueTotal})`, 'success');
          runNextQueuedPick(false);
          return;
        }
        clearPickState();
        toast(`Mapped "${col}"`, 'success');
        focusAppBackIfAllowed();
      } else if (slot.startsWith('af_step_next:')) {
        isAfSlot = true;
        const stepNum = Number(slot.slice('af_step_next:'.length) || 1);
        const steps = getWizardSteps();
        const ws = steps[stepNum - 1];
        if (ws) {
          const dupCol = Object.keys(afState.mapping.fields || {}).find(
            (c) => afState.mapping.fields[c] && afState.mapping.fields[c].selector === r.selector
          );
          if (dupCol) {
            clearPickState();
            toast(`Wrong element! "${r.selector}" is already mapped to input field "${dupCol}". Pick the Next button!`, 'error');
            focusAppBackIfAllowed();
            return;
          }
          if (r.action_type && r.action_type !== 'click' && r.tag !== 'button' && r.tag !== 'a') {
            clearPickState();
            toast(`That looks like an <${r.tag}> (${r.action_type}) input — please pick the Next button!`, 'warn');
            focusAppBackIfAllowed();
            return;
          }
          pushAfHistory();
          ws.next_selector = r.selector;
          if (afState.lastIssue && afState.lastIssue.slot === `step_next:${stepNum}`) renderAfIssue(null);
          clearPickState();
          toast(`${ws.label || `Step ${stepNum}`} Next Button mapped!`, 'success');
        } else {
          clearPickState();
        }
        focusAppBackIfAllowed();
      } else if (slot.startsWith('af_slot:')) {
        isAfSlot = true;
        const key = slot.slice('af_slot:'.length);
        if (key === 'submit_selector') {
          const dupCol = Object.keys(afState.mapping.fields || {}).find(
            (c) => afState.mapping.fields[c] && afState.mapping.fields[c].selector === r.selector
          );
          if (dupCol) {
            clearPickState();
            toast(`Wrong element! "${r.selector}" is already mapped to field "${dupCol}". Please pick the actual Submit button.`, 'error');
            renderAfIssue({
              title: `Cannot use "${dupCol}" as Submit Button`,
              reason: `You clicked "${r.selector}", which is already mapped to input field "${dupCol}".`,
              fix_hint: 'Click "Pick Submit Button" and click the actual Submit/Save button on the website.',
              kind: 'invalid_submit',
              slot: 'submit_selector',
              label: 'Submit Button',
              selector: r.selector,
              severity: 'error',
            });
            focusAppBackIfAllowed();
            return;
          }
          if (r.action_type && r.action_type !== 'click' && r.tag !== 'button' && r.tag !== 'a') {
            clearPickState();
            toast(`That looks like an <${r.tag}> (${r.action_type}) input — please pick the Submit button!`, 'warn');
            focusAppBackIfAllowed();
            return;
          }
          afState.mapping.save_mode = 'submit';
        }
        pushAfHistory();
        afState.mapping[key] = r.selector;
        if (key === 'submit_selector' && afState.lastIssue && ['missing_submit', 'invalid_submit', 'submit_detected'].includes(afState.lastIssue.kind)) {
          renderAfIssue(null);
        }
        clearPickState();
        toast(key === 'submit_selector' ? 'Submit Button mapped (ON)!' : 'Slot mapped!', 'success');
        focusAppBackIfAllowed();
      } else if (slot === 'sc_table') {
        clearPickState();
        pushScHistory();
        scState.config.scrape_mode = 'table';
        scState.config.table_selector = r.selector;
        scState.config.table_headers = r.headers || [];
        scState.config.selected_table_columns = [...(r.headers || [])];
        renderScSelection();
        toast(`Grabbed table (${r.row_count || 0} rows, ${(r.headers || []).length} columns)!`, 'success');
        focusAppBackIfAllowed();
      } else if (slot.startsWith('sc_col:')) {
        clearPickState();
        const id = slot.slice('sc_col:'.length);
        const col = scState.config.columns.find((x) => x.id === id);
        if (col) {
          pushScHistory();
          scState.config.scrape_mode = 'list';
          col.selector = r.selector;
          col.count = r.count || 1;
          renderScSelection();
          toast(`Matched ${col.count} items for "${col.name}"`, 'success');
        }
        focusAppBackIfAllowed();
      } else if (slot.startsWith('sc_pag:')) {
        clearPickState();
        const key = slot.slice('sc_pag:'.length);
        pushScHistory();
        scState.config[key] = r.selector;
        renderScSelection();
        toast('Pagination button mapped!', 'success');
        focusAppBackIfAllowed();
      } else if (slot === 'tr_table') {
        clearPickState();
        trState.builder.rule.table_selector = r.selector || '';
        trState.builder.headers = Array.isArray(r.headers) ? r.headers : [];
        if ($('trBuilderDetails')) $('trBuilderDetails').open = true;
        renderTrBuilder();
        toast(`Table mapped (${r.row_count || 0} rows, ${trState.builder.headers.length} columns)!`, 'success');
        focusAppBackIfAllowed();
      } else if (slot.startsWith('tr_sel:')) {
        clearPickState();
        const key = slot.slice('tr_sel:'.length);
        const tag = String(r.tag || '').toLowerCase();
        const act = String(r.action_type || '').toLowerCase();
        if (key === 'submit_selector' && ['select', 'textarea'].includes(tag)) {
          toast(`Please pick a clickable button/link, not <${tag}>!`, 'warn');
          focusAppBackIfAllowed();
          return;
        }
        if (key === 'submit_selector' && tag === 'input' && !['click', 'submit'].includes(act)) {
          toast(`Please pick the Submit button, not a ${act} input!`, 'warn');
          focusAppBackIfAllowed();
          return;
        }
        const finalSel = key === 'pagination_next_selector'
          ? String(r.selector || '')
          : normalizeTrRowSelector(r.selector || '');
        trState.builder.rule[key] = finalSel;
        if (key === 'pagination_next_selector' && (!trState.builder.rule.pagination_mode || trState.builder.rule.pagination_mode === 'none')) {
          trState.builder.rule.pagination_mode = 'next';
        }
        if ($('trBuilderDetails')) $('trBuilderDetails').open = true;
        renderTrBuilder();
        const lbl = (TR_PICK_SLOTS.find((x) => x.key === key) || {}).label || key;
        toast(`${lbl} mapped! Click Eye to verify.`, 'success');
        focusAppBackIfAllowed();
      } else if (slot.startsWith('tr_extra:')) {
        clearPickState();
        const idx = Number(slot.slice('tr_extra:'.length));
        const list = Array.isArray(trState.builder.rule.extra_actions) ? trState.builder.rule.extra_actions : [];
        if (list[idx]) {
          const item = list[idx];
          const tag = String(r.tag || '').toLowerCase();
          const act = String(r.action_type || '').toLowerCase();
          // Auto-match control type from the actual clicked DOM element to prevent mismatch errors
          let detected = item.kind || 'input';
          if (tag === 'select') detected = 'dropdown';
          else if (act === 'checkbox') detected = 'checkbox';
          else if (['button', 'a'].includes(tag) || act === 'submit') detected = 'click';
          else if (tag === 'input' || tag === 'textarea') detected = 'input';
          if (detected !== item.kind) {
            item.kind = detected;
            item.value_mode = detected === 'checkbox' ? 'check' : 'constant';
          }
          item.selector = normalizeTrRowSelector(r.selector || '');
          if (!item.label || /^Field \d+$/.test(item.label)) item.label = `${item.kind} ${idx + 1}`;
          if ($('trBuilderDetails')) $('trBuilderDetails').open = true;
          renderTrBuilder();
          toast(`Extra field "${item.label}" mapped! Click Eye to verify.`, 'success');
        }
        focusAppBackIfAllowed();
      } else if (!isAfSlot) {
        clearPickState();
      }
      return;
    }

    if (ev.type === 'api_sniffed') {
      scState.apis.unshift(ev.api);
      if (scState.apis.length > 20) scState.apis.pop();
      renderScSelection();
      return;
    }

    if (ev.type === 'autofill_issue') {
      renderAfIssue(ev.issue || null);
      return;
    }

    if (ev.type === 'autofill_status') {
      setStatusPill('afStatusPill', ev.state);
      $('afStatusDetail').textContent = ev.detail || '';
      const isOtp = ev.state === 'PAUSED_OTP';
      $('afOtpBanner').hidden = !isOtp;
      if (isOtp) $('afOtpText').textContent = ev.detail;
      const isPaused = ev.state === 'PAUSED' || ev.state === 'PAUSED_OTP' || ev.state === 'PAUSED_ERROR';
      afState.paused = isPaused;
      if (ev.state === 'RUNNING' || ev.state === 'SLOW_SERVER_WAIT' || ev.state === 'AUTO_RECOVERING' || isPaused) {
        afState.running = true;
      }
      if (isPaused) {
        stopAfTimer(false);
      } else if (ev.state === 'RUNNING' || ev.state === 'SLOW_SERVER_WAIT' || ev.state === 'AUTO_RECOVERING') {
        startAfTimer(false);
      } else if (ev.state === 'COMPLETED' || ev.state === 'STOPPED' || ev.state === 'ERROR') {
        stopAfTimer(false);
      }
      applyAfVisualState(ev.state);
      $('afPauseResumeBtn').disabled = !afState.running;
      $('afStopBtn').disabled = !afState.running;
      $('afPauseResumeBtn').textContent = isPaused ? 'Resume' : 'Pause';
      $('afStartAllBtn').disabled = afState.running;
      $('afTestOneBtn').disabled = afState.running;
      if (afState.running) $('afRetryFailedBtn').disabled = true;
      return;
    }

    if (ev.type === 'autofill_progress') {
      const fc = Number(ev.failed || 0);
      $('afKpiTotal').textContent = String(ev.total);
      $('afKpiCompleted').textContent = String(ev.completed);
      $('afKpiRemaining').textContent = String(ev.pending);
      $('afSetupFailed').textContent = String(fc);
      const fs = $('afKpiFailedSub');
      fs.textContent = `Failed: ${fc}`;
      fs.classList.toggle('has-failed', fc > 0);
      $('afRetryFailedBtn').textContent = `Retry Failed (${fc})`;
      if (ev.eta_sec > 0) {
        afHasEta = true;
        afEtaBaseSec = Number(ev.eta_sec);
        afEtaUpdatedMs = Date.now();
        if (afState.running && !afState.paused) renderAfClockTick();
      } else if (ev.pending === 0 && ev.total > 0) {
        afHasEta = false;
      }
      $('afProgressPct').textContent = `${Number(ev.percent || 0).toFixed(1)}%`;
      $('afProgressBar').style.width = `${ev.percent || 0}%`;
      $('afCurrentRow').textContent = ev.current_row || 'Row: -';
      $('afSpeedRpm').textContent = `${Number(ev.rpm || 0).toFixed(1)} rows/min`;
      return;
    }

    if (ev.type === 'autofill_done') {
      stopAfTimer(false);
      afState.running = false;
      afState.paused = false;
      if (ev.summary) afState.summary = ev.summary;
      renderAfSummary();
      renderAfPreflight();
      $('afPauseResumeBtn').disabled = true;
      $('afStopBtn').disabled = true;
      $('afStartAllBtn').disabled = false;
      $('afTestOneBtn').disabled = false;
      $('afOtpBanner').hidden = true;
      return;
    }

    if (ev.type === 'scraper_status') {
      setStatusPill('scStatusPill', ev.state);
      $('scStatusDetail').textContent = ev.detail || '';
      const isOtp = ev.state === 'PAUSED_OTP';
      $('scOtpBanner').hidden = !isOtp;
      if (isOtp) $('scOtpText').textContent = ev.detail;
      const isPaused = ev.state === 'PAUSED' || ev.state === 'PAUSED_OTP';
      scState.paused = isPaused;
      if (ev.state === 'RUNNING' || ev.state === 'AUTO_RECOVERING' || isPaused) scState.running = true;
      if (isPaused) {
        stopScTimer(false);
      } else if (ev.state === 'RUNNING' || ev.state === 'AUTO_RECOVERING') {
        startScTimer(false);
      } else if (ev.state === 'COMPLETED' || ev.state === 'STOPPED' || ev.state === 'ERROR') {
        stopScTimer(false);
      }
      applyScVisualState(ev.state);
      $('scPauseResumeBtn').disabled = !scState.running;
      $('scStopBtn').disabled = !scState.running;
      $('scPauseResumeBtn').textContent = isPaused ? 'Resume' : 'Pause';
      $('scStartBtn').disabled = scState.running;
      $('scTestPageBtn').disabled = scState.running;
      return;
    }

    if (ev.type === 'scraper_progress') {
      $('scKpiPages').textContent = String(ev.pages);
      $('scKpiRows').textContent = String(ev.rows);
      $('scKpiDupes').textContent = String(ev.duplicates);
      scLastRps = Number(ev.rps || 0);
      const clock = formatClock(ev.elapsed_sec);
      $('scKpiElapsed').textContent = scLastRps > 0 ? `${clock} (${scLastRps}/s)` : clock;
      if (ev.output_path) {
        scState.lastOutputPath = ev.output_path;
        $('scOutputBadge').textContent = ev.output_path;
      }
      renderPreviewTable(ev.headers, ev.preview);
      return;
    }

    if (ev.type === 'scraper_done') {
      stopScTimer(false);
      scState.running = false;
      scState.paused = false;
      $('scPauseResumeBtn').disabled = true;
      $('scStopBtn').disabled = true;
      $('scStartBtn').disabled = false;
      $('scTestPageBtn').disabled = false;
      $('scOtpBanner').hidden = true;
      if (ev.output_path) {
        scState.lastOutputPath = ev.output_path;
        $('scSendToAutofillBtn').hidden = false;
        $('scOutputBadge').textContent = ev.output_path;
      }
      if (ev.preview && ev.preview.length) renderPreviewTable(ev.headers, ev.preview);
      return;
    }

    if (ev.type === 'rules_log') {
      addTrLog(ev.message, ev.level || 'info');
      return;
    }

    if (ev.type === 'rules_status') {
      setStatusPill('trStatusPill', ev.state);
      $('trStatusDetail').textContent = ev.detail || '';
      const isPaused = ev.state === 'PAUSED' || ev.state === 'PAUSED_OTP';
      const isTerminal = ev.state === 'STOPPED' || ev.state === 'COMPLETED' || ev.state === 'ERROR' || ev.state === 'READY';
      trState.paused = isPaused;
      if (ev.state === 'RUNNING' || isPaused) trState.running = true;
      if (isTerminal) { trState.running = false; trState.paused = false; }
      $('trPauseResumeBtn').disabled = !trState.running;
      $('trStopBtn').disabled = !trState.running;
      $('trPauseResumeBtn').textContent = isPaused ? 'Resume' : 'Pause';
      $('trSubmitApprovedBtn').disabled = trState.running || getTrApprovedCount() === 0;
      renderTrCards();
      return;
    }

    if (ev.type === 'rules_progress') {
      $('trKpiTotal').textContent = String(ev.total || ev.processed || 0);
      $('trKpiMatched').textContent = String(ev.matched || 0);
      $('trKpiSubmitted').textContent = String(ev.submitted || 0);
      $('trKpiSkipped').textContent = String(ev.skipped || 0);
      $('trCurrentInfo').textContent = ev.current || '';
      if (Array.isArray(ev.rows)) {
        trState.rows = ev.rows;
        renderTrPreviewTable();
      }
      return;
    }

    if (ev.type === 'rules_done') {
      trState.running = false;
      trState.paused = false;
      if (Array.isArray(ev.rows)) trState.rows = ev.rows;
      const sum = ev.summary || {};
      $('trKpiTotal').textContent = String(sum.total ?? trState.rows.length);
      $('trKpiMatched').textContent = String(sum.matched ?? 0);
      $('trKpiSubmitted').textContent = String(sum.submitted ?? 0);
      $('trKpiSkipped').textContent = String(sum.skipped ?? 0);
      $('trPauseResumeBtn').disabled = true;
      $('trPauseResumeBtn').textContent = 'Pause';
      $('trStopBtn').disabled = true;
      $('trExportReportBtn').disabled = trState.rows.length === 0;
      renderTrCards();
      renderTrPreviewTable();
      if (ev.error) {
        toast(`Custom Rule error: ${ev.error}`, 'error');
      } else if (sum.mode === 'dry_run' && sum.pag_mode === 'next' && Number(sum.pages_visited || 1) > 1) {
        const msg = `Dry-Run scanned ${sum.pages_visited} pages. Go back to Page 1 before Submit Approved (or click Run).`;
        $('trStatusDetail').textContent = msg;
        addTrLog(msg, 'warn');
        toast(msg, 'warn');
      } else if (sum.report_path) {
        toast(`Done! Report saved to ${sum.report_path}`, 'success');
      } else {
        toast(`Custom Rule done: ${sum.matched || 0} matched, ${sum.submitted || 0} submitted, ${sum.skipped || 0} skipped`, 'success');
      }
      return;
    }
  };

  // ---------- Mode 3: Max-10 Persistent Interactive Custom Rules ----------
  const MAX_CUSTOM_RULES = 10;

  const createDefaultTrRule = () => ({
    preset_id: '',
    name: '',
    rule_type: 'json',
    url_pattern: '*',
    enabled: true,
    highlight_rows: true,
    lookup_mode: 'off',
    lookup_page_column: '',
    lookup_key_column: '',
    lookup_value_column: '',
    expr_condition: '',
    js_code: '',
    js_stage: 'before',
    custom_js_before: '',
    custom_js_row: '',
    custom_js_after: '',
    table_selector: '',
    id_column: '',
    primary_column: '',
    secondary_column: '',
    status_column: '',
    use_secondary: true,
    primary_weight: 60,
    secondary_weight: 40,
    threshold: 90,
    min_gap: 3,
    delimiter: 'auto',
    checkbox_selector: '',
    checkbox_action: 'check',
    dropdown_selector: '',
    dropdown_search_selector: '',
    cache_dropdown: true,
    input_selector: '',
    input_value_mode: 'matched_id',
    input_constant: '',
    submit_selector: '',
    action_mode: 'match_and_submit',
    skip_if_checked: false,
    skip_ambiguous: true,
    wait_after_checkbox_ms: 400,
    wait_after_submit_ms: 900,
    condition_logic: 'AND',
    conditions: [],
    extra_actions: [],
    pagination_mode: 'none',
    pagination_next_selector: '',
    max_pages: 0,
  });

  const TR_PICK_SLOTS = [
    { key: 'table_selector', label: '1. Table', mode: 'table', hint: 'HTML table (div cards: use .js)' },
    { key: 'checkbox_selector', label: '2. Checkbox', mode: 'single', hint: 'Row checkbox (optional)' },
    { key: 'dropdown_selector', label: '3. Dropdown', mode: 'single', hint: 'Row select/Select2 (optional)' },
    { key: 'input_selector', label: '4. Input Box', mode: 'single', hint: 'Row text input (optional)' },
    { key: 'submit_selector', label: '5. Submit Button', mode: 'single', hint: 'Row Submit/Save btn' },
    { key: 'pagination_next_selector', label: '6. Next / Load More', mode: 'single', hint: 'Optional (for Next / Load More)' },
  ];

  const normalizeTrRowSelector = (rawSel) => {
    const s = String(rawSel || '').trim();
    if (!s) return '';
    // Keep td/th column position while stripping leading table/tbody/tr index
    const m = s.match(/\btr(?::nth-[a-z-]+\(\d+\))?\s*>\s*((?:td|th)(?::nth-[a-z-]+\(\d+\))?\s*>\s*.+)$/i);
    if (m && m[1]) return m[1].trim();
    // Convert ASP.NET GridView IDs (#ctl00_..._ctl02_btnSave -> [id$='_btnSave'])
    if (s.startsWith('#') && /_ctl\d+_/i.test(s)) {
      const parts = s.split(/_ctl\d+_/i);
      const tail = parts[parts.length - 1];
      if (tail) return `[id$='_${tail}']`;
    }
    return s;
  };

  const guessUrlPattern = (url) => {
    const u = String(url || '').trim();
    if (!u) return '*';
    try {
      const host = new URL(/^https?:\/\//i.test(u) ? u : `https://${u}`).hostname;
      return host ? `*${host}*` : '*';
    } catch {
      return '*';
    }
  };

  const trState = {
    presets: [], // max 10 saved rules, ordered #1 (newest/pinned) -> #10 (oldest)
    activePresetId: '',
    matchedRuleId: '',
    renamingId: '',
    deleteAllArmed: false,
    stagedRule: null, // { fileName, lines, rule } — staged after upload until Run / Save / Remove
    lookup: { loaded: false, file_name: '', file_path: '', file_type: '', sheets: [], sheet_name: '', columns: [], total: 0 },
    lookupOpts: { mode: 'off', page_col: '', key_col: '', val_col: '' },
    rule: createDefaultTrRule(),
    builder: { editingId: '', headers: [], rule: createDefaultTrRule() },
    rows: [],
    running: false,
    paused: false,
  };

  const renderTrBuilder = () => {
    const grid = $('trPickGrid');
    if (!grid) return;
    const b = trState.builder;
    const r = b.rule || createDefaultTrRule();

    if ($('trBuilderModeChip')) {
      $('trBuilderModeChip').textContent = b.editingId ? `Editing: ${r.name || b.editingId}` : 'New Rule';
    }
    if ($('trBName') && document.activeElement !== $('trBName')) $('trBName').value = r.name || '';
    if ($('trBUrl') && document.activeElement !== $('trBUrl')) $('trBUrl').value = r.url_pattern || '';
    if ($('trBActionMode')) $('trBActionMode').value = r.action_mode || 'match_and_submit';
    const impMode = r.input_value_mode || 'matched_id';
    if ($('trBInputMode')) $('trBInputMode').value = impMode;
    if ($('trBInputConstWrap')) $('trBInputConstWrap').hidden = impMode !== 'constant';
    if ($('trBInputConst') && document.activeElement !== $('trBInputConst')) $('trBInputConst').value = r.input_constant || '';
    if ($('trBPagMode')) $('trBPagMode').value = r.pagination_mode || (r.pagination_next_selector ? 'next' : 'none');
    if ($('trBThreshold') && document.activeElement !== $('trBThreshold')) $('trBThreshold').value = String(r.threshold ?? 90);
    if ($('trBMaxPages') && document.activeElement !== $('trBMaxPages')) $('trBMaxPages').value = String(r.max_pages ?? 0);
    const stCond = (Array.isArray(r.conditions) && r.conditions[0]) ? String(r.conditions[0].value || '') : '';
    if ($('trBStatusContains') && document.activeElement !== $('trBStatusContains')) $('trBStatusContains').value = stCond;

    grid.innerHTML = TR_PICK_SLOTS.map((slot) => {
      const val = String(r[slot.key] || '').trim();
      return `
        <div class="tr-pick-slot ${val ? 'mapped' : ''}">
          <div class="tr-pick-slot-head">
            <span>${escapeHtml(slot.label)}</span>
            <span class="hint-chip">${val ? 'Mapped' : 'Empty'}</span>
          </div>
          <code class="tr-pick-sel" title="${escapeHtml(val || slot.hint)}">${escapeHtml(val || slot.hint)}</code>
          <div class="tr-pick-slot-actions">
            <button type="button" class="btn btn-xs btn-primary tr-b-pick" data-key="${slot.key}" data-mode="${slot.mode}" data-label="${escapeHtml(slot.label)}">${val ? 'Re-Pick' : 'Pick'}</button>
            <button type="button" class="btn btn-xs btn-secondary tr-b-flash" data-key="${slot.key}" ${val ? '' : 'disabled'} aria-label="Flash verify ${escapeHtml(slot.label)}">Eye</button>
            <button type="button" class="btn btn-xs btn-danger-ghost tr-b-clear" data-key="${slot.key}" ${val ? '' : 'disabled'} aria-label="Clear ${escapeHtml(slot.label)}">&times;</button>
          </div>
        </div>`;
    }).join('');

    const fillColSel = (id, curVal, emptyLabel) => {
      const el = $(id);
      if (!el) return;
      const opts = [...(b.headers || [])];
      if (curVal && !opts.includes(curVal)) opts.push(curVal);
      el.innerHTML = [`<option value="">${emptyLabel}</option>`]
        .concat(opts.map((c) => `<option value="${escapeHtml(c)}" ${c === curVal ? 'selected' : ''}>${escapeHtml(c)}</option>`))
        .join('');
    };
    fillColSel('trBIdCol', r.id_column || '', '— Auto —');
    fillColSel('trBPrimaryCol', r.primary_column || '', '— Auto —');
    fillColSel('trBSecondaryCol', r.secondary_column || '', '— None —');
    fillColSel('trBStatusCol', r.status_column || '', '— None —');

    // Render dynamic unlimited Extra Row Fields repeater
    const extraListEl = $('trExtraList');
    const extras = Array.isArray(r.extra_actions) ? r.extra_actions : [];
    if ($('trExtraCountChip')) $('trExtraCountChip').textContent = String(extras.length);
    const dl = $('trExtraColHints');
    if (dl) {
      const hintCols = Array.from(new Set([...(b.headers || []), ...((trState.lookup && trState.lookup.columns) || [])]));
      dl.innerHTML = hintCols.map((c) => `<option value="${escapeHtml(c)}"></option>`).join('');
    }
    if (extraListEl) {
      extraListEl.innerHTML = extras.map((ex, i) => {
        const kind = String(ex.kind || 'checkbox');
        const sel = String(ex.selector || '').trim();
        const vmode = String(ex.value_mode || (kind === 'checkbox' ? 'check' : 'constant'));
        const showValInput = (kind === 'input' || kind === 'dropdown') && ['constant', 'lookup_col', 'row_col'].includes(vmode);
        const ph = vmode === 'lookup_col' ? 'Excel/JSON col' : (vmode === 'row_col' ? 'Table col' : (kind === 'dropdown' ? 'Option text' : 'Text value'));
        let vmodeHtml = '';
        if (kind === 'checkbox') {
          vmodeHtml = `<select class="input input-sm tr-ex-vmode" data-idx="${i}">
            <option value="check" ${vmode === 'check' ? 'selected' : ''}>Check</option>
            <option value="uncheck" ${vmode === 'uncheck' ? 'selected' : ''}>Uncheck</option>
            <option value="toggle" ${vmode === 'toggle' ? 'selected' : ''}>Toggle</option>
          </select>`;
        } else if (kind === 'input') {
          vmodeHtml = `<select class="input input-sm tr-ex-vmode" data-idx="${i}">
            <option value="constant" ${vmode === 'constant' ? 'selected' : ''}>Fixed Text</option>
            <option value="lookup_col" ${vmode === 'lookup_col' ? 'selected' : ''}>Excel/JSON Col</option>
            <option value="lookup_value" ${vmode === 'lookup_value' ? 'selected' : ''}>File Value Col</option>
            <option value="row_col" ${vmode === 'row_col' ? 'selected' : ''}>Table Col</option>
            <option value="matched_id" ${vmode === 'matched_id' ? 'selected' : ''}>Matched ID</option>
            <option value="matched_text" ${vmode === 'matched_text' ? 'selected' : ''}>Matched Text</option>
            <option value="primary" ${vmode === 'primary' ? 'selected' : ''}>Row Name</option>
          </select>`;
        } else if (kind === 'dropdown') {
          vmodeHtml = `<select class="input input-sm tr-ex-vmode" data-idx="${i}">
            <option value="constant" ${vmode === 'constant' ? 'selected' : ''}>Option Text</option>
            <option value="lookup_col" ${vmode === 'lookup_col' ? 'selected' : ''}>Excel/JSON Col</option>
            <option value="lookup_value" ${vmode === 'lookup_value' ? 'selected' : ''}>File Value Col</option>
            <option value="row_col" ${vmode === 'row_col' ? 'selected' : ''}>Table Col</option>
            <option value="matched_text" ${vmode === 'matched_text' ? 'selected' : ''}>Matched Text</option>
          </select>`;
        }
        return `
          <div class="tr-extra-row ${sel ? 'mapped' : ''}" data-idx="${i}">
            <select class="input input-sm tr-extra-kind tr-ex-kind" data-idx="${i}" aria-label="Field type">
              <option value="checkbox" ${kind === 'checkbox' ? 'selected' : ''}>Checkbox</option>
              <option value="input" ${kind === 'input' ? 'selected' : ''}>Input</option>
              <option value="dropdown" ${kind === 'dropdown' ? 'selected' : ''}>Dropdown</option>
              <option value="click" ${kind === 'click' ? 'selected' : ''}>Click Btn</option>
            </select>
            <input type="text" class="input input-sm tr-extra-label tr-ex-label" data-idx="${i}" placeholder="Label (optional)" value="${escapeHtml(ex.label || '')}" aria-label="Field label" />
            ${vmodeHtml}
            ${showValInput ? `<input type="text" class="input input-sm tr-extra-val tr-ex-val" data-idx="${i}" list="trExtraColHints" placeholder="${ph}" value="${escapeHtml(ex.value || '')}" aria-label="Field value" />` : ''}
            <code class="tr-extra-sel" title="${escapeHtml(sel || 'Not picked yet')}">${escapeHtml(sel || 'Empty')}</code>
            <button type="button" class="btn btn-xs btn-primary tr-ex-pick" data-idx="${i}">${sel ? 'Re-Pick' : 'Pick'}</button>
            <button type="button" class="btn btn-xs btn-secondary tr-ex-flash" data-idx="${i}" ${sel ? '' : 'disabled'} aria-label="Flash verify extra field">Eye</button>
            <button type="button" class="btn btn-xs btn-danger-ghost tr-ex-del" data-idx="${i}" aria-label="Remove extra field">&times;</button>
          </div>`;
      }).join('');
    }
  };

  const addTrLog = (msg, level = 'info') => {
    const box = $('trLogBox');
    if (!box) return;
    const div = document.createElement('div');
    div.className = `log-line ${level}`;
    div.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
    box.appendChild(div);
    while (box.children.length > 250) box.removeChild(box.firstChild);
    box.scrollTop = box.scrollHeight;
  };

  const getTrApprovedCount = () =>
    (trState.rows || []).filter((r) => r.approved && r.decision === 'DRY_RUN_MATCH').length;

  const urlMatchesWildcard = (url, pattern) => {
    const u = String(url || '').trim().toLowerCase();
    const p = String(pattern || '').trim().toLowerCase();
    if (!u || !p) return false;
    if (p === '*') return false; // only highlight explicit URL patterns
    return p.split(',').some((raw) => {
      let tok = raw.trim();
      if (!tok) return false;
      if (!tok.startsWith('*') && !tok.startsWith('http')) tok = `*${tok}*`;
      const esc = tok.replace(/[.+^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*').replace(/\?/g, '.');
      try { return new RegExp(`^${esc}$`, 'i').test(u); } catch { return false; }
    });
  };

  const computeTrMatchedId = () => {
    const url = ($('trUrlInput') && $('trUrlInput').value.trim()) || '';
    if (!url) { trState.matchedRuleId = ''; return ''; }
    const hit = (trState.presets || []).find((p) => p.enabled !== false && urlMatchesWildcard(url, p.url_pattern));
    trState.matchedRuleId = hit ? hit.id : '';
    return trState.matchedRuleId;
  };

  const getActiveTrRuleItem = () =>
    (trState.presets || []).find((p) => p.id === trState.activePresetId) || null;

  const renderTrSlotMeter = () => {
    const count = Math.min(MAX_CUSTOM_RULES, (trState.presets || []).length);
    const badge = $('trRuleCountBadge');
    const meter = $('trSlotMeter');
    const dots = $('trMeterDots');
    if (badge) badge.textContent = `${count} / ${MAX_CUSTOM_RULES}`;
    if (meter) {
      meter.classList.toggle('full', count >= MAX_CUSTOM_RULES);
      meter.title = count >= MAX_CUSTOM_RULES ? `Limit reached (${MAX_CUSTOM_RULES}/${MAX_CUSTOM_RULES}): Adding a new rule automatically removes #${MAX_CUSTOM_RULES} (oldest).` : `${MAX_CUSTOM_RULES - count} slot(s) free`;
    }
    if (dots) {
      dots.innerHTML = Array.from({ length: MAX_CUSTOM_RULES }, (_, i) =>
        `<span class="tr-meter-dot ${i < count ? 'filled' : ''}"></span>`
      ).join('');
    }
  };

  const renderTrCards = () => {
    renderTrSlotMeter();
    const wrap = $('trRuleCards');
    if (!wrap) return;
    const list = (trState.presets || []).slice(0, MAX_CUSTOM_RULES);
    if ($('trDeleteAllBtn')) {
      $('trDeleteAllBtn').hidden = list.length < 2;
      if (!trState.deleteAllArmed) $('trDeleteAllBtn').textContent = 'Delete All';
    }
    computeTrMatchedId();
    const matchChip = $('trActiveMatchChip');
    if (matchChip) {
      const mItem = list.find((x) => x.id === trState.matchedRuleId);
      matchChip.hidden = !mItem;
      if (mItem) matchChip.textContent = `URL Match: ${mItem.name}`;
    }

    if (!list.length) {
      wrap.innerHTML = `
        <div class="empty-state">
          <span>No saved rules yet. Click <strong>Upload Rule / Script</strong> above to save a <strong>.rule.json</strong> or <strong>.js</strong> rule permanently (max ${MAX_CUSTOM_RULES}).</span>
        </div>`;
      return;
    }

    const isFull = list.length >= MAX_CUSTOM_RULES;
    wrap.innerHTML = list.map((item, idx) => {
      const rank = idx + 1;
      const isJs = item.rule_type === 'js';
      const isOn = item.enabled !== false;
      const isSel = trState.activePresetId === item.id;
      const isMatch = isOn && trState.matchedRuleId === item.id;
      const isLastWillEvict = isFull && rank === MAX_CUSTOM_RULES;
      const r = item.rule || {};
      const stage = String(r.js_stage || 'before');
      const threshold = Number(r.threshold ?? 90);
      const maxPages = Math.max(1, Number(r.max_pages ?? 1));
      const actionMode = String(r.action_mode || 'match_and_submit');
      const lines = Number(r.lines || String(r.js_code || '').split('\n').length || 0);

      const quickToolsHtml = isJs
        ? `
          <label class="tr-quick-field">
            <span>Run On</span>
            <select class="input input-sm tr-card-js-stage" data-id="${escapeHtml(item.id)}" ${isOn ? '' : 'disabled'}>
              <option value="before" ${stage === 'before' ? 'selected' : ''}>Whole Page</option>
              <option value="row" ${stage === 'row' ? 'selected' : ''}>Per Table Row</option>
              <option value="after" ${stage === 'after' ? 'selected' : ''}>After Table</option>
            </select>
          </label>
          <span class="hint-chip tabular">${lines} line${lines === 1 ? '' : 's'}</span>`
        : `
          <label class="tr-quick-field">
            <span>Action</span>
            <select class="input input-sm tr-card-action" data-id="${escapeHtml(item.id)}" ${isOn ? '' : 'disabled'}>
              <option value="match_and_submit" ${actionMode === 'match_and_submit' ? 'selected' : ''}>Match &amp; Submit</option>
              <option value="match_only" ${actionMode === 'match_only' ? 'selected' : ''}>Match Only</option>
              <option value="action_only" ${actionMode === 'action_only' ? 'selected' : ''}>Click / Check Only</option>
            </select>
          </label>
          ${actionMode !== 'action_only' ? `
          <label class="tr-quick-field">
            <span>Match %</span>
            <input type="number" class="input input-sm tabular tr-quick-num tr-card-threshold" data-id="${escapeHtml(item.id)}" min="50" max="100" value="${threshold}" ${isOn ? '' : 'disabled'} />
          </label>` : ''}
          <label class="tr-quick-field">
            <span>Pages</span>
            <input type="number" class="input input-sm tabular tr-quick-num tr-card-maxpages" data-id="${escapeHtml(item.id)}" min="0" max="5000" value="${Number(r.max_pages ?? 0)}" title="0 = Unlimited (auto-stop at last page)" ${isOn ? '' : 'disabled'} />
          </label>`;

      const runDisabled = trState.running || !isOn;
      const showDryRun = !isJs || stage === 'row';

      const isRenaming = trState.renamingId === item.id;
      const titleHtml = isRenaming
        ? `<input type="text" class="input input-sm tr-rename-input" data-id="${escapeHtml(item.id)}" value="${escapeHtml(item.name)}" aria-label="Rename rule" />
           <button type="button" class="btn btn-xs btn-emerald tr-rename-save" data-id="${escapeHtml(item.id)}">Save</button>
           <button type="button" class="btn btn-xs btn-secondary tr-rename-cancel" data-id="${escapeHtml(item.id)}">Cancel</button>`
        : `<span class="tr-rule-name">${escapeHtml(item.name)}</span>`;

      return `
        <div class="tr-rule-card ${isSel ? 'selected' : ''} ${isMatch ? 'matched-url' : ''} ${isOn ? '' : 'is-off'}" data-tr-card="${escapeHtml(item.id)}">
          <div class="tr-rule-card-top">
            <div class="tr-rule-title-group">
              <span class="tr-rank-pill" title="Rule slot #${rank}">#${rank}</span>
              <span class="tr-lang-badge ${isJs ? 'l3' : 'l1'}">${isJs ? 'JS SCRIPT' : 'RULE JSON'}</span>
              ${titleHtml}
              <code class="tr-url-pill" title="@match ${escapeHtml(item.url_pattern || '*')}">@match ${escapeHtml(item.url_pattern || '*')}</code>
              ${isMatch ? `<span class="tr-match-pill">Matches URL</span>` : ''}
              ${isLastWillEvict ? `<span class="tr-evict-warn" title="Adding an 11th rule removes this oldest rule">Next Replaced</span>` : ''}
            </div>
            <label class="slot-switch" title="Turn rule ON or OFF">
              <input type="checkbox" class="tr-card-toggle" data-id="${escapeHtml(item.id)}" ${isOn ? 'checked' : ''} aria-label="Toggle ${escapeHtml(item.name)}" />
              <span class="switch-track"></span>
              <span class="switch-label ${isOn ? 'on' : 'off'}">${isOn ? 'ON' : 'OFF'}</span>
            </label>
          </div>

          <div class="tr-rule-controls">
            <div class="tr-quick-tools">
              ${quickToolsHtml}
            </div>
            <div class="tr-card-actions">
              <button type="button" class="btn btn-xs btn-emerald tr-card-run" data-id="${escapeHtml(item.id)}" ${runDisabled ? 'disabled' : ''}>Run</button>
              ${showDryRun ? `<button type="button" class="btn btn-xs btn-primary tr-card-dryrun" data-id="${escapeHtml(item.id)}" ${runDisabled ? 'disabled' : ''}>Dry-Run</button>` : ''}
              ${showDryRun ? `<button type="button" class="btn btn-xs btn-secondary tr-card-testone" data-id="${escapeHtml(item.id)}" ${runDisabled ? 'disabled' : ''}>Test 1</button>` : ''}
              ${!isJs ? `<button type="button" class="btn btn-xs btn-secondary tr-card-edit" data-id="${escapeHtml(item.id)}" title="Open in Visual Picker to edit/re-pick buttons">Edit</button>` : ''}
              <button type="button" class="btn btn-xs btn-secondary tr-card-rename" data-id="${escapeHtml(item.id)}" title="Rename this rule">Rename</button>
              <button type="button" class="btn btn-xs btn-secondary tr-card-pin" data-id="${escapeHtml(item.id)}" ${rank === 1 ? 'disabled' : ''} title="Move to #1 (protect from auto-remove)">&uarr; Top</button>
              <button type="button" class="btn btn-xs btn-secondary tr-card-export" data-id="${escapeHtml(item.id)}" title="Download backup copy">Export</button>
              <button type="button" class="btn btn-xs btn-danger-ghost tr-card-del" data-id="${escapeHtml(item.id)}" title="Permanently delete rule" aria-label="Delete ${escapeHtml(item.name)}">&times;</button>
            </div>
          </div>
          ${item.updated_at ? `<div class="tr-rule-meta">Saved: ${escapeHtml(item.updated_at)}</div>` : ''}
        </div>`;
    }).join('');
  };

  const renderTrStagedScript = () => {
    const s = trState.stagedRule;
    const emptyBox = $('trScriptEmptyBox');
    const stagedBox = $('trStagedScriptBox');
    if (!emptyBox || !stagedBox) return;
    if (!s) {
      emptyBox.hidden = false;
      stagedBox.hidden = true;
      return;
    }
    emptyBox.hidden = true;
    stagedBox.hidden = false;
    const isJs = s.rule && s.rule.rule_type === 'js';
    const kb = $('trStagedKindBadge');
    if (kb) {
      kb.className = `tr-lang-badge ${isJs ? 'l3' : 'l1'}`;
      kb.textContent = isJs ? 'JS SCRIPT' : 'RULE JSON';
    }
    if ($('trStagedFileName')) $('trStagedFileName').textContent = s.fileName || 'script';
    if ($('trStagedMetaChip')) $('trStagedMetaChip').textContent = `${s.lines || 0} lines`;
    if ($('trStagedNameInput') && $('trStagedNameInput').value !== (s.rule.name || '')) {
      $('trStagedNameInput').value = s.rule.name || '';
    }
    if ($('trStagedDryRunBtn')) $('trStagedDryRunBtn').hidden = isJs && String(s.rule.js_stage || 'before') === 'before';
  };

  const renderTrLookupUi = () => {
    const l = trState.lookup || { loaded: false, columns: [], sheets: [], total: 0 };
    if ($('trLookupEmptyBox')) $('trLookupEmptyBox').hidden = !!l.loaded;
    if ($('trLookupBadgeBox')) $('trLookupBadgeBox').hidden = !l.loaded;
    if ($('trLookupKindBadge')) {
      const isJson = String(l.file_type || '').toLowerCase() === 'json' || String(l.file_name || '').toLowerCase().endsWith('.json');
      $('trLookupKindBadge').className = `tr-lang-badge ${isJson ? 'l1' : 'l2'}`;
      $('trLookupKindBadge').textContent = isJson ? 'JSON' : 'EXCEL';
    }
    if ($('trLookupBadge')) $('trLookupBadge').textContent = l.loaded ? (l.file_name || 'data') : '';
    if ($('trLookupRowsChip')) $('trLookupRowsChip').textContent = `${Number(l.total || 0)} rows`;
    if ($('trLookupOpts')) $('trLookupOpts').hidden = !l.loaded;
    const hasSh = l.loaded && l.sheets && l.sheets.length > 1;
    if ($('trLookupSheetWrap')) $('trLookupSheetWrap').hidden = !hasSh;
    if (hasSh && $('trLookupSheet')) {
      $('trLookupSheet').innerHTML = l.sheets
        .map((sh) => `<option value="${escapeHtml(sh)}" ${sh === l.sheet_name ? 'selected' : ''}>${escapeHtml(sh)}</option>`)
        .join('');
    }
    const fillFileSel = (id, curVal) => {
      const el = $(id);
      if (!el) return;
      const opts = ['', ...(l.columns || [])];
      if (curVal && !opts.includes(curVal)) opts.push(curVal);
      el.innerHTML = opts
        .map((c) => `<option value="${escapeHtml(c)}" ${c === curVal ? 'selected' : ''}>${escapeHtml(c || '— Select —')}</option>`)
        .join('');
    };
    fillFileSel('trLookupKeyCol', trState.lookupOpts.key_col || '');
    fillFileSel('trLookupValCol', trState.lookupOpts.val_col || '');
    if ($('trLookupMode')) $('trLookupMode').value = trState.lookupOpts.mode || 'off';
    if ($('trLookupPageCol')) $('trLookupPageCol').value = trState.lookupOpts.page_col || '';
  };

  const renderTrPreviewTable = () => {
    const wrap = $('trPreviewWrap');
    if (!wrap) return;
    const rows = trState.rows || [];
    const approvedCount = getTrApprovedCount();
    $('trSubmitApprovedBtn').textContent = `Submit Approved (${approvedCount})`;
    $('trSubmitApprovedBtn').disabled = trState.running || approvedCount === 0;
    $('trExportReportBtn').disabled = rows.length === 0;

    if (!rows.length) {
      wrap.innerHTML = `<div class="empty-state"><span>Results will appear here after you run a saved rule.</span></div>`;
      return;
    }

    const active = getActiveTrRuleItem();
    const thr = Number((active && active.rule && active.rule.threshold) || trState.rule.threshold || 90);
    const bodyHtml = rows
      .map((r, idx) => {
        const sc = Number(r.score || 0);
        const scCls = sc >= thr ? 'high' : sc >= 70 ? 'mid' : 'low';
        const d = String(r.decision || '');
        const dCls = ['DRY_RUN_MATCH', 'SUBMITTED', 'DONE'].includes(d)
          ? 'ok'
          : d.startsWith('SKIPPED') || d === 'LOW_SCORE' || d === 'AMBIGUOUS'
          ? 'warn'
          : 'bad';
        const canCheck = d === 'DRY_RUN_MATCH';
        return `
          <tr>
            <td>${canCheck ? `<input type="checkbox" class="tr-approve-cb" data-idx="${idx}" ${r.approved ? 'checked' : ''} />` : ''}</td>
            <td class="tabular">${r.page || 1}.${r.row_number || 0}</td>
            <td>${escapeHtml(r.primary || '')}</td>
            <td>${escapeHtml(r.secondary || '')}</td>
            <td><span class="tr-score-pill ${scCls}">${sc.toFixed(1)}%</span></td>
            <td><span class="tr-decision-pill ${dCls}">${escapeHtml(d)}</span></td>
            <td title="${escapeHtml(r.matched_text || '')}">${escapeHtml(r.matched_id || (r.matched_text || '').slice(0, 38) || '—')}</td>
            <td>${escapeHtml(r.reason || '')}</td>
          </tr>`;
      })
      .join('');

    wrap.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>OK</th><th>Row</th><th>Primary Name</th><th>Father/Secondary</th><th>Score</th><th>Decision</th><th>Matched Job Card / ID</th><th>Reason</th>
          </tr>
        </thead>
        <tbody>${bodyHtml}</tbody>
      </table>`;
  };

  const renderTrAll = () => {
    renderTrStagedScript();
    renderTrCards();
    renderTrLookupUi();
    renderTrPreviewTable();
  };

  const loadTrBuiltinPresets = async () => {
    const bridge = window.pywebview && window.pywebview.api;
    if (!bridge || !bridge.get_builtin_rule_presets) return;
    const res = await bridge.get_builtin_rule_presets();
    if (res && res.ok && Array.isArray(res.data)) {
      trState.presets = res.data.slice(0, MAX_CUSTOM_RULES);
      if (!trState.activePresetId && trState.presets.length) {
        trState.activePresetId = trState.presets[0].id;
        trState.rule = deepClone(trState.presets[0].rule || createDefaultTrRule());
      }
      renderTrCards();
    }
  };

  // ---------- Wire Events ----------
  const bindEvents = () => {
    $('modeAutofillBtn').addEventListener('click', () => switchMode('autofill'));
    $('modeScraperBtn').addEventListener('click', () => switchMode('scraper'));
    $('modeRulesBtn').addEventListener('click', () => switchMode('rules'));
    document.querySelectorAll('[data-af-tab]').forEach((b) => b.addEventListener('click', () => switchAfTab(b.dataset.afTab)));
    document.querySelectorAll('[data-sc-tab]').forEach((b) => b.addEventListener('click', () => switchScTab(b.dataset.scTab)));
    document.querySelectorAll('[data-tr-tab]').forEach((b) => b.addEventListener('click', () => switchTrTab(b.dataset.trTab)));
    document.querySelectorAll('[data-goto-af]').forEach((b) => b.addEventListener('click', () => switchAfTab(b.dataset.gotoAf)));
    document.querySelectorAll('[data-goto-sc]').forEach((b) => b.addEventListener('click', () => switchScTab(b.dataset.gotoSc)));
    document.querySelectorAll('[data-goto-tr]').forEach((b) => b.addEventListener('click', () => switchTrTab(b.dataset.gotoTr)));

    $('cancelPickUiBtn').addEventListener('click', cancelActivePick);
    $('afQuickPickBtn').addEventListener('click', startAfQuickPick);

    // Global Reset (Zero-Trace)
    $('globalResetBtn').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.reset_all();
      if (!res.ok) return toast(res.error, 'error');
      afState.summary = { loaded: false, file_name: '', file_path: '', sheets: [], sheet_name: '', columns: [], sample_row: {}, total: 0, completed: 0, failed: 0, pending: 0 };
      afState.mapping = { fields: {}, wizard_steps: [], save_mode: 'submit', submit_selector: '', next_selector: '', success_selector: '' };
      renderAfIssue(null);
      afState.presetName = '';
      afState.running = false; afState.paused = false;
      afState.undo = []; afState.redo = [];
      scState.config = { scrape_mode: 'list', columns: [], table_selector: '', table_headers: [], selected_table_columns: [], api_id: 0, api_url: '', api_headers: [], selected_api_columns: [], pagination_mode: 'single', next_selector: '', load_more_selector: '', max_pages: 0 };
      scState.apis = []; scState.presetName = ''; scState.lastOutputPath = '';
      scState.running = false; scState.paused = false;
      scState.undo = []; scState.redo = [];
      pickingActive = false;
      activePickSlotId = '';
      pickQueue = [];
      pickQueueIdx = 0;
      pickQueueTotal = 0;
      pickQueueActive = false;
      stopAfTimer(true);
      stopScTimer(true);
      $('afUrlInput').value = '';
      $('scUrlInput').value = '';
      $('scOutputPath').value = '';
      $('pickActiveBanner').hidden = true;
      $('afOtpBanner').hidden = true;
      $('scOtpBanner').hidden = true;
      $('afCurrentRow').textContent = 'Row: -';
      $('afSpeedRpm').textContent = '0.0 rows/min';
      $('afStatusDetail').textContent = 'Idle';
      $('scStatusDetail').textContent = 'Idle';
      $('scKpiPages').textContent = '0';
      $('scKpiRows').textContent = '0';
      $('scKpiDupes').textContent = '0';
      $('scOutputBadge').textContent = 'No output yet';
      $('afPauseResumeBtn').disabled = true;
      $('afPauseResumeBtn').textContent = 'Pause';
      $('afStopBtn').disabled = true;
      $('afStartAllBtn').disabled = false;
      $('afTestOneBtn').disabled = false;
      $('scPauseResumeBtn').disabled = true;
      $('scPauseResumeBtn').textContent = 'Pause';
      $('scStopBtn').disabled = true;
      $('scStartBtn').disabled = false;
      $('scTestPageBtn').disabled = false;
      $('scSendToAutofillBtn').hidden = true;
      $('afLogBox').innerHTML = '';
      $('scPreviewWrap').innerHTML = `<div class="empty-state">Scraped rows will appear here live.</div>`;
      trState.rows = [];
      trState.stagedRule = null;
      trState.lookup = { loaded: false, file_name: '', file_path: '', file_type: '', sheets: [], sheet_name: '', columns: [], total: 0 };
      trState.lookupOpts = { mode: 'off', page_col: '', key_col: '', val_col: '' };
      trState.running = false; trState.paused = false;
      $('trUrlInput').value = ''; $('trReportPath').value = ''; $('trLogBox').innerHTML = '';
      $('trKpiTotal').textContent = '0'; $('trKpiMatched').textContent = '0';
      $('trKpiSubmitted').textContent = '0'; $('trKpiSkipped').textContent = '0';
      $('trCurrentInfo').textContent = 'Idle';
      $('trStatusDetail').innerHTML = 'Select an ON rule above and click <strong>Run</strong> or <strong>Dry-Run</strong>.';
      setStatusPill('trStatusPill', 'READY');
      renderTrAll();
      setBrowserStatus(false, 'Browser Idle');
      setStatusPill('afStatusPill', 'READY');
      setStatusPill('scStatusPill', 'READY');
      applyAfVisualState('READY');
      applyScVisualState('READY');
      renderAfSummary(); renderAfMapping(); renderScSelection(); updateHistoryButtons();
      toast('All RAM data, temp profiles & bindings wiped (Zero-Trace Reset).', 'success');
    });

    // AutoFill File Controls
    const loadDataFile = async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.pick_data_file();
      if (!res.ok) return toast(res.error, 'error');
      if (res.cancelled) return;
      afState.summary = res.data;
      afState.mapping.fields = {};
      renderAfSummary();
      renderAfMapping();
      if (res.data.total > 0 && res.data.pending === 0 && Number(res.data.failed || 0) === 0) {
        toast(`All ${res.data.total} rows are ALREADY completed! Nothing will be re-entered.`, 'warn');
        addLog(`Loaded "${res.data.file_name}" — all ${res.data.total} rows already completed (re-entry blocked).`, 'warn');
      } else if (res.data.pending === 0 && Number(res.data.failed || 0) > 0) {
        toast(`${res.data.failed} failed row(s) ready to retry! Completed rows will stay skipped.`, 'warn');
        addLog(`Loaded "${res.data.file_name}" — ${res.data.completed} completed (skipped), ${res.data.failed} failed.`, 'warn');
      } else if (res.data.completed > 0 || Number(res.data.failed || 0) > 0) {
        toast(`Loaded ${res.data.file_name}: ${res.data.completed} completed (skipped), ${res.data.pending} pending.`, 'warn');
        addLog(`Loaded "${res.data.file_name}" — ${res.data.completed} completed (skipped), ${res.data.pending} pending, ${res.data.failed || 0} failed.`, 'info');
      } else {
        toast(`Loaded ${res.data.file_name} (${res.data.pending} pending rows)`, 'success');
      }
    };
    $('afBrowseFileBtn').addEventListener('click', loadDataFile);
    $('afReplaceFileBtn').addEventListener('click', loadDataFile);
    $('afRemoveFileBtn').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.remove_data_file();
      afState.summary = res.data;
      afState.mapping.fields = {};
      afState.undo = []; afState.redo = [];
      stopAfTimer(true);
      applyAfVisualState('READY');
      $('afCurrentRow').textContent = 'Row: -';
      $('afSpeedRpm').textContent = '0.0 rows/min';
      $('afOtpBanner').hidden = true;
      renderAfSummary(); renderAfMapping(); updateHistoryButtons();
      toast('File removed and in-RAM rows cleared.', 'info');
    });
    $('afSheetSelect').addEventListener('change', async (e) => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.load_data_file(afState.summary.file_path, e.target.value);
      if (!res.ok) return toast(res.error, 'error');
      afState.summary = res.data;
      renderAfSummary(); renderAfMapping();
    });

    // Browser Launch Controls
    const openBrowserFor = async (urlInputId, timeoutId, reset = false) => {
      const bridge = api();
      if (!bridge) return;
      const url = $(urlInputId).value.trim();
      const timeoutMs = Number($(timeoutId).value || 600000);
      toast(reset ? 'Resetting browser session...' : 'Launching browser...', 'info');
      const res = reset ? await bridge.change_url_reset(url, timeoutMs) : await bridge.open_browser(url, timeoutMs);
      if (!res.ok) return toast(res.error, 'error');
      setBrowserStatus(true, `${(res.channel || 'Browser').toUpperCase()} Live`);
      toast(`Browser ready (${res.channel || 'system'})`, 'success');
    };
    $('afOpenBrowserBtn').addEventListener('click', () => openBrowserFor('afUrlInput', 'afTimeoutSelect', false));
    $('afChangeUrlBtn').addEventListener('click', () => openBrowserFor('afUrlInput', 'afTimeoutSelect', true));
    $('scOpenBrowserBtn').addEventListener('click', () => openBrowserFor('scUrlInput', 'scTimeoutSelect', false));
    $('scChangeUrlBtn').addEventListener('click', () => openBrowserFor('scUrlInput', 'scTimeoutSelect', true));
    $('trOpenBrowserBtn').addEventListener('click', () => openBrowserFor('trUrlInput', 'afTimeoutSelect', false));

    // ---------- Custom Rules v5: Persistent Max-5 Interactive Rule Cards ----------
    const applyLibraryUpdate = (lib) => {
      if (Array.isArray(lib)) trState.presets = lib.slice(0, MAX_CUSTOM_RULES);
      if (trState.activePresetId && !trState.presets.some((x) => x.id === trState.activePresetId)) {
        trState.activePresetId = trState.presets[0] ? trState.presets[0].id : '';
      }
      renderTrCards();
    };

    const runRuleItem = async (ruleId, mode = 'live', extra = {}) => {
      const bridge = api();
      if (!bridge) return;
      const item = (trState.presets || []).find((x) => x.id === ruleId);
      if (!item) return toast('Rule not found.', 'error');
      if (item.enabled === false) {
        return toast(`"${item.name}" is OFF — turn the toggle ON to run it.`, 'warn');
      }
      trState.activePresetId = item.id;
      const r = deepClone(item.rule || createDefaultTrRule());
      trState.rule = r;
      renderTrCards();

      // Merge optional Data File lookup settings cleanly at run time
      if (trState.lookup && trState.lookup.loaded && trState.lookupOpts.mode !== 'off') {
        r.lookup_mode = trState.lookupOpts.mode;
        r.lookup_page_column = trState.lookupOpts.page_col || r.lookup_page_column || r.id_column || r.primary_column;
        r.lookup_key_column = trState.lookupOpts.key_col || r.lookup_key_column;
        r.lookup_value_column = trState.lookupOpts.val_col || r.lookup_value_column;
      }

      // Direct whole-page JS execution (survives pages with zero HTML tables!)
      const isJs = item.rule_type === 'js';
      const stage = String(r.js_stage || 'before');
      if (isJs && stage === 'before' && mode === 'live') {
        $('trStatusDetail').textContent = `Running "${item.name}" in browser...`;
        setStatusPill('trStatusPill', 'RUNNING');
        const jsCode = String(r.js_code || r.custom_js_before || '');
        const res = await bridge.run_custom_page_js(jsCode, { ...trState.lookupOpts });
        if (!res.ok) {
          setStatusPill('trStatusPill', 'ERROR');
          $('trStatusDetail').textContent = `JS Error: ${res.error}`;
          addTrLog(`JS error (${item.name}): ${res.error}`, 'error');
          return toast(`JS error: ${res.error}`, 'error');
        }
        setStatusPill('trStatusPill', 'COMPLETED');
        $('trStatusDetail').textContent = `Executed "${item.name}" successfully ✓`;
        addTrLog(`Executed "${item.name}" on whole page.`, 'success');
        toast(`Executed "${item.name}" cleanly!`, 'success');
        return;
      }

      const res = await bridge.start_table_rules(
        {
          rule: r,
          report_path: $('trReportPath').value.trim(),
          auto_resume_otp: $('trAutoResumeOtp').checked,
          timeout_ms: Number($('afTimeoutSelect').value || 600000),
          ...extra,
        },
        mode
      );
      if (!res.ok) toast(res.error, 'error');
    };

    // URL input live auto-match indicator
    if ($('trUrlInput')) {
      $('trUrlInput').addEventListener('input', () => renderTrCards());
    }

    // Stage uploaded Rule/Script file (.rule.json / .json / .js / .user.js) — user can rename, cancel, save, or Run!
    const pickAndStageRuleFile = async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.pick_any_script_file('auto');
      if (!res.ok) return toast(res.error, 'error');
      if (res.cancelled) return;

      let ruleObj;
      if (res.kind === 'json' && res.data && typeof res.data === 'object') {
        const stem = String(res.name || 'rule').replace(/\.rule\.json$|\.json$/i, '');
        ruleObj = {
          ...createDefaultTrRule(),
          ...res.data,
          rule_type: 'json',
          preset_id: res.data.preset_id || `json_${stem}`,
          name: res.data.name || stem,
          enabled: true,
          url_pattern: res.data.url_pattern || '*',
        };
      } else {
        const stem = String(res.name || 'script').replace(/\.user\.js$|\.js$/i, '');
        const code = String(res.code || '');
        ruleObj = {
          ...createDefaultTrRule(),
          rule_type: 'js',
          preset_id: `js_${stem}`,
          name: res.script_name || stem,
          enabled: true,
          url_pattern: res.url_pattern || '*',
          js_code: code,
          js_stage: 'before',
          lines: Number(res.lines || code.split('\n').length),
          custom_js_before: code,
          custom_js_row: '',
          custom_js_after: '',
        };
      }

      trState.stagedRule = { fileName: res.name, lines: Number(res.lines || 0), rule: ruleObj };
      renderTrStagedScript();
      $('trStatusDetail').textContent = `Uploaded "${res.name}" — rename if needed, then click Run & Save (or Save Only).`;
      toast(`Uploaded "${res.name}" — click Run & Save to execute & save!`, 'success');
    };

    const commitStagedRuleToLibrary = async () => {
      if (!trState.stagedRule) return null;
      const bridge = api();
      if (!bridge) return null;
      const ruleObj = deepClone(trState.stagedRule.rule);
      const customName = ($('trStagedNameInput') && $('trStagedNameInput').value.trim()) || '';
      if (customName) ruleObj.name = customName;
      const saved = await bridge.save_rule_to_library(ruleObj);
      if (!saved.ok) {
        toast(saved.error || 'Could not save rule.', 'error');
        return null;
      }
      const savedId = (saved.data && saved.data.id) || '';
      trState.activePresetId = savedId;
      trState.rule = deepClone((saved.data && saved.data.rule) || ruleObj);
      trState.stagedRule = null;
      renderTrStagedScript();
      applyLibraryUpdate(saved.library);

      const evicted = Array.isArray(saved.evicted) ? saved.evicted : [];
      if (evicted.length > 0) {
        const removedNames = evicted.map((x) => x.name).join(', ');
        addTrLog(`Limit 5/5 reached — removed oldest rule "${removedNames}" and saved "${ruleObj.name}".`, 'warn');
        toast(`Saved "${ruleObj.name}" (replaced oldest rule: "${removedNames}")`, 'warn');
      } else {
        addTrLog(`Saved rule "${ruleObj.name}" (${trState.presets.length}/${MAX_CUSTOM_RULES}).`, 'success');
        toast(`Saved "${ruleObj.name}" (${trState.presets.length}/${MAX_CUSTOM_RULES})!`, 'success');
      }
      return savedId;
    };

    $('trBrowseJsBtn').addEventListener('click', pickAndStageRuleFile);
    if ($('trReplaceJsBtn')) $('trReplaceJsBtn').addEventListener('click', pickAndStageRuleFile);
    if ($('trRemoveJsBtn')) {
      $('trRemoveJsBtn').addEventListener('click', () => {
        trState.stagedRule = null;
        renderTrStagedScript();
        $('trStatusDetail').textContent = 'Uploaded script removed — upload another file or run a saved rule.';
        toast('Uploaded script cancelled / removed.', 'info');
      });
    }
    if ($('trStagedNameInput')) {
      $('trStagedNameInput').addEventListener('input', (e) => {
        if (trState.stagedRule && trState.stagedRule.rule) {
          trState.stagedRule.rule.name = e.target.value;
        }
      });
    }
    if ($('trStagedSaveOnlyBtn')) {
      $('trStagedSaveOnlyBtn').addEventListener('click', async () => {
        await commitStagedRuleToLibrary();
      });
    }
    if ($('trStagedRunBtn')) {
      $('trStagedRunBtn').addEventListener('click', async () => {
        const savedId = await commitStagedRuleToLibrary();
        if (savedId) await runRuleItem(savedId, 'live');
      });
    }
    if ($('trStagedDryRunBtn')) {
      $('trStagedDryRunBtn').addEventListener('click', async () => {
        const savedId = await commitStagedRuleToLibrary();
        if (savedId) await runRuleItem(savedId, 'dry_run');
      });
    }

    // Clear Results only (keeps saved rules intact!)
    if ($('trResetRuleBtn')) {
      $('trResetRuleBtn').addEventListener('click', () => {
        trState.rows = [];
        if ($('trReportPath')) $('trReportPath').value = '';
        if ($('trLogBox')) $('trLogBox').innerHTML = '';
        $('trKpiTotal').textContent = '0';
        $('trKpiMatched').textContent = '0';
        $('trKpiSubmitted').textContent = '0';
        $('trKpiSkipped').textContent = '0';
        $('trCurrentInfo').textContent = 'Idle';
        setStatusPill('trStatusPill', 'READY');
        $('trStatusDetail').innerHTML = 'Results cleared — your saved rules are safe above.';
        renderTrPreviewTable();
        toast('Results cleared (saved rules kept).', 'info');
      });
    }

    // Optional Lookup Data File Controls (Excel / JSON — Auto-detect, Replace, Remove)
    const pickLookupDataFile = async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.pick_rules_lookup_file('auto');
      if (!res.ok) return toast(res.error, 'error');
      if (res.cancelled) return;
      trState.lookup = res.data || { loaded: false, columns: [], sheets: [], total: 0 };
      if (trState.lookup.columns && trState.lookup.columns.length && !trState.lookupOpts.key_col) {
        trState.lookupOpts.key_col = trState.lookup.columns[0];
      }
      if (trState.lookupOpts.mode === 'off') trState.lookupOpts.mode = 'allow_list';
      renderTrLookupUi();
      toast(`Loaded ${trState.lookup.file_name} (${trState.lookup.total} rows)`, 'success');
    };
    $('trBrowseLookupBtn').addEventListener('click', pickLookupDataFile);
    if ($('trReplaceLookupBtn')) $('trReplaceLookupBtn').addEventListener('click', pickLookupDataFile);
    $('trRemoveLookupBtn').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      await bridge.remove_rules_lookup_file();
      trState.lookup = { loaded: false, file_name: '', file_path: '', file_type: '', sheets: [], sheet_name: '', columns: [], total: 0 };
      trState.lookupOpts = { mode: 'off', page_col: '', key_col: '', val_col: '' };
      renderTrLookupUi();
      toast('Data file removed from RAM.', 'info');
    });
    if ($('trLookupSheet')) {
      $('trLookupSheet').addEventListener('change', async (e) => {
        const bridge = api();
        if (!bridge || !trState.lookup.file_path) return;
        const res = await bridge.load_rules_lookup_file(trState.lookup.file_path, e.target.value);
        if (!res.ok) return toast(res.error, 'error');
        trState.lookup = res.data;
        renderTrLookupUi();
      });
    }
    if ($('trLookupMode')) $('trLookupMode').addEventListener('change', (e) => { trState.lookupOpts.mode = e.target.value; });
    if ($('trLookupPageCol')) $('trLookupPageCol').addEventListener('input', (e) => { trState.lookupOpts.page_col = e.target.value.trim(); });
    if ($('trLookupKeyCol')) $('trLookupKeyCol').addEventListener('change', (e) => { trState.lookupOpts.key_col = e.target.value; });
    if ($('trLookupValCol')) $('trLookupValCol').addEventListener('change', (e) => { trState.lookupOpts.val_col = e.target.value; });

    // Visual Rule Builder wiring (Mouse-Click Pick + Flash Verify + Save + Dry-Run First)
    renderTrBuilder();
    const syncTrBuilderToRule = () => {
      const r = trState.builder.rule;
      r.rule_type = 'json';
      r.name = ($('trBName') && $('trBName').value.trim()) || r.name || 'Visual Custom Rule';
      const typedUrl = ($('trBUrl') && $('trBUrl').value.trim()) || '';
      r.url_pattern = typedUrl || guessUrlPattern($('trUrlInput') && $('trUrlInput').value);
      r.action_mode = ($('trBActionMode') && $('trBActionMode').value) || 'match_and_submit';
      r.input_value_mode = ($('trBInputMode') && $('trBInputMode').value) || 'matched_id';
      r.input_constant = ($('trBInputConst') && $('trBInputConst').value) || '';
      if (trState.lookup && trState.lookup.loaded && trState.lookupOpts.mode && trState.lookupOpts.mode !== 'off') {
        r.lookup_mode = trState.lookupOpts.mode;
        r.lookup_page_column = trState.lookupOpts.page_col || r.lookup_page_column || r.id_column || r.primary_column;
        r.lookup_key_column = trState.lookupOpts.key_col || r.lookup_key_column;
        r.lookup_value_column = trState.lookupOpts.val_col || r.lookup_value_column;
      }
      r.id_column = ($('trBIdCol') && $('trBIdCol').value) || '';
      r.primary_column = ($('trBPrimaryCol') && $('trBPrimaryCol').value) || '';
      r.secondary_column = ($('trBSecondaryCol') && $('trBSecondaryCol').value) || '';
      r.use_secondary = !!r.secondary_column;
      r.status_column = ($('trBStatusCol') && $('trBStatusCol').value) || '';
      r.threshold = Math.min(100, Math.max(50, Number(($('trBThreshold') && $('trBThreshold').value) || 90)));
      r.pagination_mode = ($('trBPagMode') && $('trBPagMode').value) || (r.pagination_next_selector ? 'next' : 'none');
      const rawMp = $('trBMaxPages') ? Number($('trBMaxPages').value) : 0;
      r.max_pages = Number.isFinite(rawMp) && rawMp >= 0 ? Math.min(5000, Math.floor(rawMp)) : 0;
      const stVal = ($('trBStatusContains') && $('trBStatusContains').value.trim()) || '';
      r.conditions = stVal
        ? [{ enabled: true, field: r.status_column || 'Status', operator: 'contains', value: stVal, action: 'proceed' }]
        : [];
      r.enabled = true;
      return deepClone(r);
    };

    const saveTrBuilderRule = async (thenDryRun = false) => {
      const bridge = api();
      if (!bridge) return;
      const ruleObj = syncTrBuilderToRule();
      if (!ruleObj.table_selector) {
        return toast('Pick "1. Table" first from the browser!', 'warn');
      }
      const hasExtra = Array.isArray(ruleObj.extra_actions) && ruleObj.extra_actions.some((a) => a && String(a.selector || '').trim());
      if (!ruleObj.checkbox_selector && !ruleObj.dropdown_selector && !ruleObj.input_selector && !ruleObj.submit_selector && !hasExtra) {
        return toast('Pick at least one action (Checkbox, Dropdown, Input, Submit, or Extra Field)!', 'warn');
      }
      if ((ruleObj.pagination_mode === 'next' || ruleObj.pagination_mode === 'load_more') && !ruleObj.pagination_next_selector) {
        return toast(`Pick "6. Next / Load More" button for ${ruleObj.pagination_mode === 'load_more' ? 'Load More' : 'Next Page'} mode!`, 'warn');
      }
      if (trState.builder.editingId) ruleObj.preset_id = trState.builder.editingId;
      else ruleObj.preset_id = `vis_${Date.now()}`;
      const saved = await bridge.save_rule_to_library(ruleObj);
      if (!saved.ok) return toast(saved.error || 'Could not save rule.', 'error');
      const newId = saved.data && saved.data.id;
      trState.builder.editingId = newId || '';
      trState.builder.rule.preset_id = newId || '';
      applyLibraryUpdate(saved.library);
      if (newId) trState.activePresetId = newId;
      renderTrBuilder();
      renderTrCards();
      toast(`Saved rule "${ruleObj.name}"!`, 'success');
      if (thenDryRun && newId) {
        await runRuleItem(newId, 'dry_run');
      }
    };

    if ($('trAddExtraBtn')) {
      $('trAddExtraBtn').addEventListener('click', () => {
        if (!Array.isArray(trState.builder.rule.extra_actions)) trState.builder.rule.extra_actions = [];
        const n = trState.builder.rule.extra_actions.length + 1;
        trState.builder.rule.extra_actions.push({
          enabled: true,
          kind: 'checkbox',
          label: `Field ${n}`,
          selector: '',
          value_mode: 'check',
          value: '',
        });
        renderTrBuilder();
      });
    }
    if ($('trExtraList')) {
      $('trExtraList').addEventListener('click', async (e) => {
        const list = trState.builder.rule.extra_actions || [];
        const pBtn = e.target.closest('.tr-ex-pick');
        if (pBtn) {
          const i = Number(pBtn.dataset.idx);
          const item = list[i];
          if (!item) return;
          await startPick('single', item.label || `Extra ${item.kind} #${i + 1}`, `tr_extra:${i}`, item.selector || '', null, true);
          return;
        }
        const fBtn = e.target.closest('.tr-ex-flash');
        if (fBtn) {
          const item = list[Number(fBtn.dataset.idx)];
          if (!item || !item.selector) return;
          const bridge = api();
          if (!bridge) return;
          const res = await bridge.flash_verify(item.selector);
          if (!res.ok) return toast(res.error || 'Open Browser first.', 'error');
          const cnt = Number((res.data && res.data.count) ?? res.count ?? 0);
          toast(cnt > 0 ? `Flash Verify: matched ${cnt} element(s)!` : '0 matched — Re-Pick it.', cnt > 0 ? 'success' : 'warn');
          return;
        }
        const dBtn = e.target.closest('.tr-ex-del');
        if (dBtn) {
          list.splice(Number(dBtn.dataset.idx), 1);
          renderTrBuilder();
        }
      });
      $('trExtraList').addEventListener('change', (e) => {
        const list = trState.builder.rule.extra_actions || [];
        const i = Number(e.target.dataset.idx);
        const item = list[i];
        if (!item) return;
        if (e.target.classList.contains('tr-ex-kind')) {
          item.kind = e.target.value;
          item.value_mode = item.kind === 'checkbox' ? 'check' : 'constant';
          renderTrBuilder();
        } else if (e.target.classList.contains('tr-ex-vmode')) {
          item.value_mode = e.target.value;
          renderTrBuilder();
        } else if (e.target.classList.contains('tr-ex-label')) {
          item.label = e.target.value;
        } else if (e.target.classList.contains('tr-ex-val')) {
          item.value = e.target.value;
        }
      });
      $('trExtraList').addEventListener('input', (e) => {
        const list = trState.builder.rule.extra_actions || [];
        const item = list[Number(e.target.dataset.idx)];
        if (!item) return;
        if (e.target.classList.contains('tr-ex-label')) item.label = e.target.value;
        else if (e.target.classList.contains('tr-ex-val')) item.value = e.target.value;
      });
    }

    if ($('trPickGrid')) {
      $('trPickGrid').addEventListener('click', async (e) => {
        const pickBtn = e.target.closest('.tr-b-pick');
        if (pickBtn) {
          const key = pickBtn.dataset.key;
          const mode = pickBtn.dataset.mode || 'single';
          const label = pickBtn.dataset.label || key;
          const prev = String(trState.builder.rule[key] || '');
          const slotId = mode === 'table' ? 'tr_table' : `tr_sel:${key}`;
          await startPick(mode, label, slotId, prev, null, true);
          return;
        }
        const flashBtn = e.target.closest('.tr-b-flash');
        if (flashBtn) {
          const sel = String(trState.builder.rule[flashBtn.dataset.key] || '').trim();
          if (!sel) return;
          const bridge = api();
          if (!bridge) return;
          const res = await bridge.flash_verify(sel);
          if (!res.ok) return toast(res.error || 'Open Browser first to Flash Verify.', 'error');
          const cnt = Number((res.data && res.data.count) ?? res.count ?? 0);
          toast(cnt > 0 ? `Flash Verify: matched ${cnt} element(s) on page!` : '0 elements matched on current page — Re-Pick it.', cnt > 0 ? 'success' : 'warn');
          return;
        }
        const clrBtn = e.target.closest('.tr-b-clear');
        if (clrBtn) {
          const key = clrBtn.dataset.key;
          trState.builder.rule[key] = '';
          if (key === 'table_selector') trState.builder.headers = [];
          renderTrBuilder();
        }
      });
    }
    ['trBName', 'trBUrl', 'trBActionMode', 'trBInputMode', 'trBInputConst', 'trBIdCol', 'trBPrimaryCol', 'trBSecondaryCol', 'trBStatusCol', 'trBStatusContains', 'trBThreshold', 'trBPagMode', 'trBMaxPages'].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener(el.tagName === 'SELECT' ? 'change' : 'input', () => {
        const r = trState.builder.rule;
        if (id === 'trBName') r.name = el.value;
        else if (id === 'trBUrl') r.url_pattern = el.value;
        else if (id === 'trBActionMode') r.action_mode = el.value;
        else if (id === 'trBInputMode') {
          r.input_value_mode = el.value;
          if ($('trBInputConstWrap')) $('trBInputConstWrap').hidden = el.value !== 'constant';
        }
        else if (id === 'trBInputConst') r.input_constant = el.value;
        else if (id === 'trBIdCol') r.id_column = el.value;
        else if (id === 'trBPrimaryCol') r.primary_column = el.value;
        else if (id === 'trBSecondaryCol') { r.secondary_column = el.value; r.use_secondary = !!el.value; }
        else if (id === 'trBStatusCol') r.status_column = el.value;
        else if (id === 'trBStatusContains') {
          const v = el.value.trim();
          r.conditions = v ? [{ enabled: true, field: r.status_column || 'Status', operator: 'contains', value: v, action: 'proceed' }] : [];
        }
        else if (id === 'trBThreshold') r.threshold = Number(el.value || 90);
        else if (id === 'trBPagMode') r.pagination_mode = el.value;
        else if (id === 'trBMaxPages') r.max_pages = Math.max(0, Number(el.value || 0));
      });
    });
    if ($('trBSaveBtn')) $('trBSaveBtn').addEventListener('click', () => saveTrBuilderRule(false));
    if ($('trBDryRunBtn')) $('trBDryRunBtn').addEventListener('click', () => saveTrBuilderRule(true));
    if ($('trBInspectBtn')) {
      $('trBInspectBtn').addEventListener('click', async () => {
        const bridge = api();
        if (!bridge) return;
        const res = await bridge.inspect_rules_table(trState.builder.rule.table_selector || '');
        if (!res.ok) return toast(res.error || 'Open Browser on the target table page first.', 'error');
        const hdrs = Array.isArray(res.data && res.data.headers) ? res.data.headers : [];
        if (!trState.builder.rule.table_selector && res.data && res.data.table_selector) {
          trState.builder.rule.table_selector = res.data.table_selector;
        }
        trState.builder.headers = hdrs;
        renderTrBuilder();
        toast(`Loaded ${hdrs.length} table column(s)!`, 'success');
      });
    }
    if ($('trBClearBtn')) {
      $('trBClearBtn').addEventListener('click', () => {
        trState.builder = { editingId: '', headers: [], rule: createDefaultTrRule() };
        renderTrBuilder();
        toast('Builder cleared.', 'info');
      });
    }

    // Interactive Rule Card Events (click + change)
    $('trRuleCards').addEventListener('click', async (e) => {
      const runBtn = e.target.closest('.tr-card-run');
      if (runBtn) { await runRuleItem(runBtn.dataset.id, 'live'); return; }
      const dryBtn = e.target.closest('.tr-card-dryrun');
      if (dryBtn) { await runRuleItem(dryBtn.dataset.id, 'dry_run'); return; }
      const testBtn = e.target.closest('.tr-card-testone');
      if (testBtn) { await runRuleItem(testBtn.dataset.id, 'test_one'); return; }
      const editBtn = e.target.closest('.tr-card-edit');
      if (editBtn) {
        const item = (trState.presets || []).find((x) => x.id === editBtn.dataset.id);
        if (!item) return;
        trState.builder.editingId = item.id;
        trState.builder.rule = { ...createDefaultTrRule(), ...deepClone(item.rule || {}), preset_id: item.id, rule_type: 'json' };
        trState.builder.headers = [];
        renderTrBuilder();
        if ($('trBuilderDetails')) {
          $('trBuilderDetails').open = true;
          $('trBuilderDetails').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
        toast(`Loaded "${item.name}" — re-pick buttons or click Eye to verify.`, 'info');
        return;
      }
      const renBtn = e.target.closest('.tr-card-rename');
      if (renBtn) {
        trState.renamingId = renBtn.dataset.id;
        renderTrCards();
        const inp = $('trRuleCards').querySelector('.tr-rename-input');
        if (inp) { inp.focus(); inp.select(); }
        return;
      }
      const renCancel = e.target.closest('.tr-rename-cancel');
      if (renCancel) {
        trState.renamingId = '';
        renderTrCards();
        return;
      }
      const renSave = e.target.closest('.tr-rename-save');
      if (renSave) {
        const id = renSave.dataset.id;
        const inp = $('trRuleCards').querySelector(`.tr-rename-input[data-id="${id}"]`);
        const newName = (inp && inp.value.trim()) || '';
        if (!newName) return toast('Rule name cannot be empty.', 'warn');
        const bridge = api();
        if (!bridge) return;
        const res = await bridge.update_rule_quick(id, { name: newName });
        if (!res.ok) return toast(res.error || 'Rename failed.', 'error');
        trState.renamingId = '';
        applyLibraryUpdate(res.library);
        toast(`Renamed to "${newName}"`, 'success');
        return;
      }
      const pinBtn = e.target.closest('.tr-card-pin');
      if (pinBtn) {
        const bridge = api();
        if (!bridge) return;
        const res = await bridge.pin_rule_to_top(pinBtn.dataset.id);
        if (!res.ok) return toast(res.error, 'error');
        applyLibraryUpdate(res.library);
        toast('Moved to #1 (protected from auto-replace)!', 'success');
        return;
      }
      const expBtn = e.target.closest('.tr-card-export');
      if (expBtn) {
        const bridge = api();
        if (!bridge) return;
        const res = await bridge.export_saved_rule(expBtn.dataset.id);
        if (!res.ok) return toast(res.error, 'error');
        if (!res.cancelled) toast(`Exported ${res.name}`, 'success');
        return;
      }
      const delBtn = e.target.closest('.tr-card-del');
      if (delBtn) {
        const bridge = api();
        if (!bridge) return;
        const item = (trState.presets || []).find((x) => x.id === delBtn.dataset.id);
        const res = await bridge.delete_rule_from_library(delBtn.dataset.id);
        if (!res.ok) return toast(res.error, 'error');
        applyLibraryUpdate(res.library);
        toast(`Deleted rule "${item ? item.name : delBtn.dataset.id}"`, 'info');
        return;
      }
      // Selecting a card (ignore clicks on switches/inputs)
      if (!e.target.closest('label.slot-switch, input, select, button')) {
        const card = e.target.closest('[data-tr-card]');
        if (card) {
          const item = (trState.presets || []).find((x) => x.id === card.dataset.trCard);
          if (item) {
            trState.activePresetId = item.id;
            trState.rule = deepClone(item.rule || createDefaultTrRule());
            renderTrCards();
          }
        }
      }
    });

    $('trRuleCards').addEventListener('keydown', (e) => {
      if (!e.target.classList.contains('tr-rename-input')) return;
      if (e.key === 'Enter') {
        e.preventDefault();
        const saveBtn = $('trRuleCards').querySelector(`.tr-rename-save[data-id="${e.target.dataset.id}"]`);
        if (saveBtn) saveBtn.click();
      } else if (e.key === 'Escape') {
        trState.renamingId = '';
        renderTrCards();
      }
    });

    if ($('trDeleteAllBtn')) {
      let delTimer = null;
      $('trDeleteAllBtn').addEventListener('click', async () => {
        const btn = $('trDeleteAllBtn');
        if (!trState.deleteAllArmed) {
          trState.deleteAllArmed = true;
          btn.textContent = 'Confirm Delete All?';
          clearTimeout(delTimer);
          delTimer = setTimeout(() => {
            trState.deleteAllArmed = false;
            btn.textContent = 'Delete All';
          }, 4000);
          return;
        }
        clearTimeout(delTimer);
        trState.deleteAllArmed = false;
        btn.textContent = 'Delete All';
        const bridge = api();
        if (!bridge) return;
        const res = await bridge.clear_all_rules_library();
        if (!res.ok) return toast(res.error || 'Could not clear rules.', 'error');
        trState.activePresetId = '';
        trState.renamingId = '';
        applyLibraryUpdate(res.library);
        toast(`Deleted ${Number(res.removed || 0)} saved rule(s).`, 'info');
      });
    }

    $('trRuleCards').addEventListener('change', async (e) => {
      const t = e.target;
      const id = t.dataset.id;
      if (!id) return;
      const bridge = api();
      if (!bridge) return;

      if (t.classList.contains('tr-card-toggle')) {
        const res = await bridge.toggle_rule_enabled(id, t.checked);
        if (!res.ok) return toast(res.error, 'error');
        applyLibraryUpdate(res.library);
        toast(`Rule turned ${t.checked ? 'ON' : 'OFF'}`, 'info');
      } else if (t.classList.contains('tr-card-js-stage')) {
        const res = await bridge.update_rule_quick(id, { js_stage: t.value });
        if (!res.ok) return toast(res.error, 'error');
        applyLibraryUpdate(res.library);
      } else if (t.classList.contains('tr-card-action')) {
        const res = await bridge.update_rule_quick(id, { action_mode: t.value });
        if (!res.ok) return toast(res.error, 'error');
        applyLibraryUpdate(res.library);
      } else if (t.classList.contains('tr-card-threshold')) {
        const v = Math.min(100, Math.max(50, Number(t.value || 90)));
        t.value = String(v);
        const res = await bridge.update_rule_quick(id, { threshold: v });
        if (!res.ok) return toast(res.error, 'error');
        applyLibraryUpdate(res.library);
      } else if (t.classList.contains('tr-card-maxpages')) {
        const raw = Number(t.value);
        const v = Number.isFinite(raw) && raw >= 0 ? Math.min(5000, Math.floor(raw)) : 0;
        t.value = String(v);
        const res = await bridge.update_rule_quick(id, { max_pages: v });
        if (!res.ok) return toast(res.error, 'error');
        applyLibraryUpdate(res.library);
      }
    });

    $('trPreviewWrap').addEventListener('change', (e) => {
      if (e.target.classList.contains('tr-approve-cb')) {
        const idx = Number(e.target.dataset.idx);
        if (trState.rows[idx]) {
          trState.rows[idx].approved = e.target.checked;
          const cnt = getTrApprovedCount();
          $('trSubmitApprovedBtn').textContent = `Submit Approved (${cnt})`;
          $('trSubmitApprovedBtn').disabled = trState.running || cnt === 0;
        }
      }
    });

    $('trSubmitApprovedBtn').addEventListener('click', () => {
      const approved = trState.rows.filter((r) => r.approved && r.decision === 'DRY_RUN_MATCH');
      if (!approved.length) return toast('No approved rows checked.', 'warn');
      if (!trState.activePresetId) return toast('Select a rule card first.', 'warn');
      runRuleItem(trState.activePresetId, 'submit_approved', {
        approved_entries: approved.map((r) => ({ page: r.page || 1, row_number: r.row_number, row_key: r.row_key })),
        approved_keys: approved.map((r) => r.row_key),
        approved_row_numbers: approved.map((r) => r.row_number),
      });
    });
    $('trPauseResumeBtn').addEventListener('click', async () => {
      if (trState.paused) await api().resume_table_rules();
      else await api().pause_table_rules();
    });
    $('trStopBtn').addEventListener('click', async () => api().stop_table_rules());
    $('trExportReportBtn').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      let path = $('trReportPath').value.trim();
      if (!path) {
        const picked = await bridge.pick_rules_report_file();
        if (!picked.ok || picked.cancelled) return;
        path = picked.path;
        $('trReportPath').value = path;
      }
      const res = await bridge.export_rules_report(path, trState.rows);
      if (!res.ok) return toast(res.error, 'error');
      toast(`Exported ${res.count} rows to ${res.path}`, 'success');
    });
    $('trClearLogBtn').addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      $('trLogBox').innerHTML = '';
    });

    // AutoFill Mapping Toolbar
    $('afUndoBtn').addEventListener('click', undoAf);
    $('afRedoBtn').addEventListener('click', redoAf);
    $('afClearAllMapBtn').addEventListener('click', () => {
      pushAfHistory();
      afState.mapping = { fields: {}, wizard_steps: [], save_mode: 'submit', submit_selector: '', next_selector: '', success_selector: '' };
      renderAfIssue(null);
      renderAfMapping();
      toast('Cleared all AutoFill bindings', 'info');
    });
    const startAfWizardQuickPick = async () => {
      if (pickQueueActive && pickingActive) {
        await cancelActivePick();
        toast('Quick Pick stopped', 'info');
        return;
      }
      const steps = getWizardSteps();
      if (!steps.length) return;
      const missingSteps = steps
        .map((ws, idx) => ({ ws, sn: idx + 1 }))
        .filter(({ ws }) => !String(ws.next_selector || '').trim());
      const targets = missingSteps.length ? missingSteps : steps.map((ws, idx) => ({ ws, sn: idx + 1 }));
      pickQueue = targets.map(({ ws, sn }) => ({
        mode: 'single',
        label: `${ws.label || `Step ${sn}`} Next Button`,
        slotId: `af_step_next:${sn}`,
        prevSelector: ws.next_selector || '',
        isRepick: !!ws.next_selector,
      }));
      if (afState.mapping.save_mode !== 'autosave' && (!afState.mapping.submit_selector || !missingSteps.length)) {
        pickQueue.push({
          mode: 'single',
          label: 'Final Submit Button',
          slotId: 'af_slot:submit_selector',
          prevSelector: afState.mapping.submit_selector || '',
          isRepick: !!afState.mapping.submit_selector,
        });
      }
      pickQueueIdx = 0;
      pickQueueTotal = pickQueue.length;
      pickQueueActive = true;
      await runNextQueuedPick(true);
    };

    const applyWizardPreset = (totalSteps) => {
      const targetNextCount = Math.max(0, Number(totalSteps || 1) - 1);
      pushAfHistory();
      if (!Array.isArray(afState.mapping.wizard_steps)) afState.mapping.wizard_steps = [];
      const cur = afState.mapping.wizard_steps;
      if (targetNextCount < cur.length) {
        afState.mapping.wizard_steps = cur.slice(0, targetNextCount);
      } else {
        while (afState.mapping.wizard_steps.length < targetNextCount) {
          const n = afState.mapping.wizard_steps.length + 1;
          afState.mapping.wizard_steps.push({ id: `ws_${Date.now()}_${n}`, label: `Step ${n}`, next_selector: '' });
        }
      }
      const newTotal = getTotalSteps();
      Object.values(afState.mapping.fields || {}).forEach((m) => {
        if (m && Number(m.step || 1) > newTotal) m.step = newTotal;
      });
      renderAfMapping();
      toast(
        newTotal === 1
          ? 'Switched to Simple 1-Page Form'
          : `Set up ${newTotal}-step form (${targetNextCount} Next + Final Submit)!`,
        'success'
      );
    };

    $('afAddWizardStepBtn').addEventListener('click', () => {
      pushAfHistory();
      if (!Array.isArray(afState.mapping.wizard_steps)) afState.mapping.wizard_steps = [];
      const n = afState.mapping.wizard_steps.length + 1;
      afState.mapping.wizard_steps.push({ id: `ws_${Date.now()}_${n}`, label: `Step ${n}`, next_selector: '' });
      renderAfMapping();
      toast(`Added Step ${n} Next button (${afState.mapping.wizard_steps.length + 1}-step form)`, 'success');
    });
    $('afWizardQuickPickBtn').addEventListener('click', startAfWizardQuickPick);
    document.querySelectorAll('.wiz-preset-btn').forEach((btn) => {
      btn.addEventListener('click', () => applyWizardPreset(Number(btn.dataset.wizSteps || 1)));
    });
    $('afSavePresetBtn').addEventListener('click', async () => {
      const res = await api().save_preset('map', afState.mapping);
      if (!res.ok) return toast(res.error, 'error');
      if (res.cancelled) return;
      afState.presetName = res.name;
      renderAfMapping();
      toast(`Saved preset ${res.name} (selectors only, zero data)`, 'success');
    });
    $('afLoadPresetBtn').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.load_preset('map');
      if (!res.ok) return toast(res.error, 'error');
      if (res.cancelled) return;
      if (!res.data || typeof res.data !== 'object' || Array.isArray(res.data) || !('fields' in res.data || 'submit_selector' in res.data)) {
        return toast('Invalid .map.json preset file.', 'error');
      }
      pushAfHistory();
      afState.mapping = {
        fields: res.data.fields || {},
        wizard_steps: Array.isArray(res.data.wizard_steps) ? res.data.wizard_steps : [],
        save_mode: res.data.save_mode === 'autosave' ? 'autosave' : 'submit',
        submit_selector: res.data.submit_selector || '',
        next_selector: res.data.next_selector || '',
        success_selector: res.data.success_selector || '',
      };
      afState.presetName = res.name;
      // Warn on column mismatch
      const loadedCols = new Set(afState.summary.columns || []);
      if (loadedCols.size > 0) {
        const missing = Object.keys(afState.mapping.fields).filter((c) => !loadedCols.has(c));
        if (missing.length) toast(`Column mismatch warning: missing ${missing.slice(0, 3).join(', ')}`, 'warn');
      }
      renderAfMapping();
      toast(`Loaded preset ${res.name}`, 'success');
    });
    $('afUnloadPresetBtn').addEventListener('click', () => {
      afState.presetName = '';
      renderAfMapping();
      toast('Preset unloaded', 'info');
    });

    // Delegated clicks for AutoFill mapping & Flash Verify
    document.addEventListener('click', async (e) => {
      const t = e.target;
      if (t.closest('[data-flow-focus]')) {
        const key = t.closest('[data-flow-focus]').dataset.flowFocus;
        const target = $(`afWizRow_${key}`);
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'center' });
      } else if (t.closest('[data-flow-pick-submit]')) {
        afState.mapping.save_mode = 'submit';
        const prev = afState.mapping.submit_selector || '';
        const qInfo = prev ? { index: 1, total: 1, can_skip: false, is_repick: true } : null;
        await startPick('single', 'Final Submit Button', 'af_slot:submit_selector', prev, qInfo, true);
      } else if (t.closest('[data-pf-action]')) {
        const pfBtn = t.closest('[data-pf-action]');
        const act = pfBtn.dataset.pfAction;
        if (act === 'setup') switchAfTab('setup');
        else if (act === 'map') switchAfTab('map');
        else if (act === 'pick-submit') {
          afState.mapping.save_mode = 'submit';
          switchAfTab('map');
          await startPick('single', 'Submit Button', 'af_slot:submit_selector', afState.mapping.submit_selector || '', null, true);
        } else if (act === 'pick-step-next') {
          const sn = Number(pfBtn.dataset.stepNum || 1);
          const ws = getWizardSteps()[sn - 1];
          switchAfTab('map');
          await startPick('single', `${(ws && ws.label) || `Step ${sn}`} Next Button`, `af_step_next:${sn}`, (ws && ws.next_selector) || '', null, true);
        }
      } else if (t.closest('[data-issue-act]')) {
        const btn = t.closest('[data-issue-act]');
        const act = btn.dataset.issueAct;
        if (act === 'dismiss') {
          renderAfIssue(null);
        } else if (act === 'goto-map') {
          switchAfTab('map');
        } else if (act === 'goto-setup') {
          switchAfTab('setup');
        } else if (act === 'repick-step-next') {
          const sn = Number(btn.dataset.stepNum || 1);
          const lbl = btn.dataset.label || `Step ${sn} Next Button`;
          if (afState.running) await api().stop_autofill();
          renderAfIssue(null);
          switchAfTab('map');
          const ws = getWizardSteps()[sn - 1];
          const prev = (ws && ws.next_selector) || '';
          const qInfo = prev ? { index: 1, total: 1, can_skip: false, is_repick: true } : null;
          await startPick('single', lbl, `af_step_next:${sn}`, prev, qInfo, true);
        } else if (act === 'set-autosave') {
          pushAfHistory();
          afState.mapping.save_mode = 'autosave';
          renderAfIssue(null);
          renderAfMapping();
          toast('Submit Button turned OFF (Auto-Save mode). Note: Start will still warn if the website has a Submit button.', 'info');
        } else if (act === 'force-autosave') {
          const bridge = api();
          if (!bridge) return;
          renderAfIssue(null);
          startAfTimer(true);
          const cfg = buildAfConfig();
          cfg.confirm_autosave = true;
          const res = await bridge.start_autofill(cfg, !!afState.lastRunTestOne);
          if (!res.ok) { stopAfTimer(true); toast(res.error, 'error'); }
        } else if (act === 'pick-submit') {
          if (afState.running) await api().stop_autofill();
          afState.mapping.save_mode = 'submit';
          renderAfIssue(null);
          switchAfTab('map');
          await startPick('single', 'Submit Button', 'af_slot:submit_selector', afState.mapping.submit_selector || '', null, true);
        } else if (act === 'repick-col') {
          const col = btn.dataset.col;
          if (afState.running) await api().stop_autofill();
          renderAfIssue(null);
          switchAfTab('map');
          const prev = (afState.mapping.fields[col] && afState.mapping.fields[col].selector) || '';
          const qInfo = prev ? { index: 1, total: 1, can_skip: false, is_repick: true } : null;
          await startPick('single', col, `af_col:${col}`, prev, qInfo, true);
        } else if (act === 'repick-slot') {
          const slot = btn.dataset.slot;
          const lbl = btn.dataset.label || slot;
          if (afState.running) await api().stop_autofill();
          renderAfIssue(null);
          switchAfTab('map');
          const prev = afState.mapping[slot] || '';
          const qInfo = prev ? { index: 1, total: 1, can_skip: false, is_repick: true } : null;
          await startPick('single', lbl, `af_slot:${slot}`, prev, qInfo, true);
        } else if (act === 'flash') {
          const sel = btn.dataset.sel;
          if (sel) {
            if (afState.running) await api().stop_autofill();
            const res = await api().flash_verify(sel);
            const count = Number((res.data && res.data.count) ?? res.count ?? 0);
            if (!res.ok) toast(res.error || 'Flash Verify failed', 'error');
            else if (count > 0) toast(`Flash Verify: ${count} element(s) highlighted`, 'success');
            else toast('Selector not visible on current page — Re-Pick it', 'warn');
          }
        }
      } else if (t.closest('.af-step-pick')) {
        const btn = t.closest('.af-step-pick');
        const sn = Number(btn.dataset.stepNum || 1);
        const slotId = `af_step_next:${sn}`;
        if (pickingActive && activePickSlotId === slotId) {
          await cancelActivePick();
          return;
        }
        pickQueue = []; pickQueueActive = false;
        const ws = getWizardSteps()[sn - 1];
        const prev = (ws && ws.next_selector) || '';
        const qInfo = prev ? { index: 1, total: 1, can_skip: false, is_repick: true } : null;
        await startPick('single', btn.dataset.label || `Step ${sn} Next Button`, slotId, prev, qInfo, true);
      } else if (t.closest('.af-step-del')) {
        const idx = Number(t.closest('.af-step-del').dataset.stepIdx);
        pushAfHistory();
        const removedStepNum = idx + 1;
        afState.mapping.wizard_steps.splice(idx, 1);
        const newTotal = getTotalSteps();
        Object.values(afState.mapping.fields || {}).forEach((m) => {
          if (!m) return;
          const st = Number(m.step || 1);
          if (st > removedStepNum) m.step = st - 1;
          else if (st > newTotal) m.step = newTotal;
        });
        renderAfMapping();
        toast(`Removed Step ${removedStepNum}`, 'info');
      } else if (t.closest('.af-pick-btn')) {
        const col = t.closest('.af-pick-btn').dataset.col;
        const slotId = `af_col:${col}`;
        if (pickingActive && activePickSlotId === slotId) {
          await cancelActivePick();
          return;
        }
        pickQueue = []; pickQueueActive = false;
        const prev = (afState.mapping.fields[col] && afState.mapping.fields[col].selector) || '';
        const qInfo = prev ? { index: 1, total: 1, can_skip: false, is_repick: true } : null;
        await startPick('single', col, slotId, prev, qInfo, true);
      } else if (t.closest('.af-clear-col-btn')) {
        const col = t.closest('.af-clear-col-btn').dataset.col;
        pushAfHistory();
        delete afState.mapping.fields[col];
        renderAfMapping();
      } else if (t.closest('.af-slot-pick')) {
        const btn = t.closest('.af-slot-pick');
        const slotId = `af_slot:${btn.dataset.slot}`;
        if (pickingActive && activePickSlotId === slotId) {
          await cancelActivePick();
          return;
        }
        if (btn.dataset.slot === 'submit_selector') {
          afState.mapping.save_mode = 'submit';
        }
        pickQueue = []; pickQueueActive = false;
        const prev = afState.mapping[btn.dataset.slot] || '';
        const qInfo = prev ? { index: 1, total: 1, can_skip: false, is_repick: true } : null;
        await startPick('single', btn.dataset.label, slotId, prev, qInfo, true);
      } else if (t.closest('.af-slot-clear')) {
        const slot = t.closest('.af-slot-clear').dataset.slot;
        pushAfHistory();
        afState.mapping[slot] = '';
        renderAfMapping();
      } else if (t.closest('.af-flash-btn')) {
        const sel = t.closest('.af-flash-btn').dataset.sel;
        if (!sel) return;
        const res = await api().flash_verify(sel);
        if (!res.ok) toast(res.error || 'Flash Verify failed', 'error');
        else {
          const count = Number((res.data && res.data.count) ?? res.count ?? 0);
          if (count > 0) toast(`Flash Verify: ${count} element(s) highlighted`, 'success');
          else toast('Selector did not match any visible element on current page', 'warn');
        }
      } else if (t.closest('.sc-col-pick')) {
        const id = t.closest('.sc-col-pick').dataset.id;
        const col = scState.config.columns.find((x) => x.id === id);
        if (col) await startPick('list', col.name, `sc_col:${id}`, col.selector || '');
      } else if (t.closest('.sc-col-del')) {
        const id = t.closest('.sc-col-del').dataset.id;
        pushScHistory();
        scState.config.columns = scState.config.columns.filter((x) => x.id !== id);
        renderScSelection();
      } else if (t.closest('.sc-use-api')) {
        const apiId = Number(t.closest('.sc-use-api').dataset.id);
        const found = scState.apis.find((a) => a.id === apiId);
        if (found) {
          pushScHistory();
          scState.config.scrape_mode = 'api';
          scState.config.api_id = found.id;
          scState.config.api_url = found.url;
          scState.config.api_headers = [...found.headers];
          scState.config.selected_api_columns = [...found.headers];
          renderScSelection();
          toast(`Selected JSON API (${found.count} records)`, 'success');
        }
      } else if (t.closest('.sc-pag-pick')) {
        const btn = t.closest('.sc-pag-pick');
        await startPick('single', btn.dataset.label, `sc_pag:${btn.dataset.slot}`);
      } else if (t.closest('.sc-pag-clear')) {
        const slot = t.closest('.sc-pag-clear').dataset.slot;
        pushScHistory();
        scState.config[slot] = '';
        renderScSelection();
      }
    });

    document.addEventListener('change', (e) => {
      const t = e.target;
      if (t.id === 'afSubmitToggle') {
        pushAfHistory();
        afState.mapping.save_mode = t.checked ? 'submit' : 'autosave';
        if (!t.checked && afState.lastIssue && ['missing_submit', 'invalid_submit'].includes(afState.lastIssue.kind)) {
          renderAfIssue(null);
        } else if (t.checked && afState.lastIssue && afState.lastIssue.kind === 'submit_detected') {
          renderAfIssue(null);
        }
        renderAfMapping();
        toast(
          t.checked
            ? 'Submit Button ON — pick the website\'s Submit button'
            : 'Submit Button OFF (Auto-Save — Start will still warn if site has a Submit button)',
          'info'
        );
        return;
      }
      if (t.classList.contains('af-action-select')) {
        const col = t.dataset.col;
        pushAfHistory();
        if (!afState.mapping.fields[col]) afState.mapping.fields[col] = { selector: '', action_type: t.value, step: 1 };
        else afState.mapping.fields[col].action_type = t.value;
      } else if (t.classList.contains('af-field-step')) {
        const col = t.dataset.col;
        const st = Math.max(1, Number(t.value || 1));
        pushAfHistory();
        if (!afState.mapping.fields[col]) afState.mapping.fields[col] = { selector: '', action_type: 'text', step: st };
        else afState.mapping.fields[col].step = st;
        renderAfWizard();
      } else if (t.classList.contains('af-step-label')) {
        const idx = Number(t.dataset.stepIdx);
        const ws = getWizardSteps()[idx];
        if (ws) {
          pushAfHistory();
          ws.label = t.value.trim() || `Step ${idx + 1}`;
          renderAfMapping();
        }
      } else if (t.classList.contains('sc-col-name')) {
        const col = scState.config.columns.find((x) => x.id === t.dataset.id);
        if (col) { pushScHistory(); col.name = t.value.trim() || col.name; }
      } else if (t.classList.contains('sc-col-type')) {
        const col = scState.config.columns.find((x) => x.id === t.dataset.id);
        if (col) { pushScHistory(); col.extract_type = t.value; }
      } else if (t.classList.contains('sc-tbl-col')) {
        const col = t.dataset.col;
        pushScHistory();
        if (t.checked && !scState.config.selected_table_columns.includes(col)) scState.config.selected_table_columns.push(col);
        if (!t.checked) scState.config.selected_table_columns = scState.config.selected_table_columns.filter((c) => c !== col);
      } else if (t.classList.contains('sc-api-col')) {
        const col = t.dataset.col;
        pushScHistory();
        if (t.checked && !scState.config.selected_api_columns.includes(col)) scState.config.selected_api_columns.push(col);
        if (!t.checked) scState.config.selected_api_columns = scState.config.selected_api_columns.filter((c) => c !== col);
      }
    });

    // AutoFill Run Controls
    const buildAfConfig = () => ({
      mappings: Object.entries(afState.mapping.fields)
        .filter(([, v]) => v && v.selector)
        .map(([column, v]) => ({ column, selector: v.selector, action_type: v.action_type || 'text', step: Number(v.step || 1) })),
      wizard_steps: getWizardSteps().map((ws, i) => ({
        id: ws.id || `ws_${i + 1}`,
        label: ws.label || `Step ${i + 1}`,
        next_selector: ws.next_selector || '',
      })),
      save_mode: afState.mapping.save_mode === 'autosave' ? 'autosave' : 'submit',
      submit_selector: afState.mapping.submit_selector,
      next_selector: afState.mapping.next_selector,
      success_selector: afState.mapping.success_selector,
      target_url: $('afUrlInput').value.trim(),
      pacing: $('afPacingSelect').value,
      timeout_ms: Number($('afTimeoutSelect').value || 600000),
      auto_resume_otp: $('afAutoResumeOtp').checked,
      debug_snapshot: $('afDebugSnapshot').checked,
      max_auto_retries: Number($('afMaxRetriesSelect').value || 2),
      skip_failed: $('afSkipFailed').checked,
    });
    $('afTestOneBtn').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      afState.lastRunTestOne = true;
      startAfTimer(true);
      const res = await bridge.start_autofill(buildAfConfig(), true);
      if (!res.ok) { stopAfTimer(true); toast(res.error, 'error'); }
    });
    $('afStartAllBtn').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      afState.lastRunTestOne = false;
      startAfTimer(true);
      const res = await bridge.start_autofill(buildAfConfig(), false);
      if (!res.ok) { stopAfTimer(true); toast(res.error, 'error'); }
    });
    $('afRetryFailedBtn').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      startAfTimer(true);
      const res = await bridge.retry_failed_rows(buildAfConfig());
      if (!res.ok) { stopAfTimer(true); toast(res.error, 'error'); return; }
      if (res.data && res.data.summary) {
        afState.summary = res.data.summary;
        renderAfSummary();
      }
      toast(`Retrying ${res.data.reset_count} failed row(s) — completed rows stay skipped!`, 'info');
    });
    $('afPauseResumeBtn').addEventListener('click', async () => {
      if (afState.paused) await api().resume_autofill();
      else await api().pause_autofill();
    });
    $('afOtpResumeBtn').addEventListener('click', async () => api().resume_autofill());
    $('afStopBtn').addEventListener('click', async () => api().stop_autofill());
    $('afUnmarkLastBtn').addEventListener('click', async () => {
      const res = await api().unmark_last_row();
      if (!res.ok) return toast(res.error, 'error');
      afState.summary = res.data.summary;
      renderAfSummary();
      toast(`Unmarked Row #${res.data.unmarked_index + 1}`, 'success');
    });
    $('afClearLogBtn').addEventListener('click', () => { $('afLogBox').innerHTML = ''; });

    // Scraper Selection Controls
    $('scPickOutputBtn').addEventListener('click', async () => {
      const res = await api().pick_output_file($('scFormatSelect').value);
      if (!res.ok) return toast(res.error, 'error');
      if (!res.cancelled) $('scOutputPath').value = res.path;
    });
    $('scClearOutputBtn').addEventListener('click', () => { $('scOutputPath').value = ''; });
    $('scUndoBtn').addEventListener('click', undoSc);
    $('scRedoBtn').addEventListener('click', redoSc);
    $('scGrabTableBtn').addEventListener('click', () => startPick('table', 'HTML Table', 'sc_table'));
    $('scClearTableBtn').addEventListener('click', () => {
      pushScHistory();
      scState.config.table_selector = '';
      scState.config.table_headers = [];
      scState.config.selected_table_columns = [];
      if (scState.config.scrape_mode === 'table') scState.config.scrape_mode = 'list';
      renderScSelection();
    });
    $('scToggleApiBtn').addEventListener('click', async () => {
      $('scApiPanel').hidden = !$('scApiPanel').hidden;
      if (!$('scApiPanel').hidden) {
        const res = await api().get_sniffed_apis();
        if (res.ok) { scState.apis = res.data || []; renderScSelection(); }
      }
    });
    $('scRefreshApiBtn').addEventListener('click', async () => {
      const res = await api().get_sniffed_apis();
      if (res.ok) { scState.apis = res.data || []; renderScSelection(); }
    });
    $('scClearApiBtn').addEventListener('click', async () => {
      await api().clear_sniffed_apis();
      scState.apis = [];
      renderScSelection();
    });
    $('scAddColBtn').addEventListener('click', () => {
      pushScHistory();
      scState.config.scrape_mode = 'list';
      scState.config.columns.push({
        id: `c_${Date.now()}_${Math.floor(Math.random() * 1000)}`,
        name: `Column_${scState.config.columns.length + 1}`,
        selector: '',
        extract_type: 'text',
        count: 0,
      });
      renderScSelection();
    });
    $('scClearAllBtn').addEventListener('click', () => {
      pushScHistory();
      scState.config = { scrape_mode: 'list', columns: [], table_selector: '', table_headers: [], selected_table_columns: [], api_id: 0, api_url: '', api_headers: [], selected_api_columns: [], pagination_mode: 'single', next_selector: '', load_more_selector: '', max_pages: 0 };
      renderScSelection();
      toast('Cleared scraper selection', 'info');
    });
    $('scPaginationMode').addEventListener('change', (e) => {
      pushScHistory();
      scState.config.pagination_mode = e.target.value;
      renderScSelection();
    });
    $('scMaxPages').addEventListener('change', (e) => {
      scState.config.max_pages = Math.max(0, Number(e.target.value || 0));
    });
    $('scSavePresetBtn').addEventListener('click', async () => {
      const recipe = {
        scrape_mode: scState.config.scrape_mode,
        columns: scState.config.columns,
        table_selector: scState.config.table_selector,
        selected_table_columns: scState.config.selected_table_columns,
        pagination_mode: scState.config.pagination_mode,
        next_selector: scState.config.next_selector,
        load_more_selector: scState.config.load_more_selector,
        max_pages: scState.config.max_pages,
      };
      const res = await api().save_preset('scrape', recipe);
      if (!res.ok) return toast(res.error, 'error');
      if (res.cancelled) return;
      scState.presetName = res.name;
      renderScSelection();
      toast(`Saved recipe ${res.name} (selectors only)`, 'success');
    });
    $('scLoadPresetBtn').addEventListener('click', async () => {
      const bridge = api();
      if (!bridge) return;
      const res = await bridge.load_preset('scrape');
      if (!res.ok) return toast(res.error, 'error');
      if (res.cancelled) return;
      if (!res.data || typeof res.data !== 'object' || Array.isArray(res.data)) {
        return toast('Invalid .scrape.json recipe file.', 'error');
      }
      pushScHistory();
      scState.config = { ...scState.config, ...res.data };
      scState.presetName = res.name;
      renderScSelection();
      toast(`Loaded recipe ${res.name}`, 'success');
    });
    $('scUnloadPresetBtn').addEventListener('click', () => {
      scState.presetName = '';
      renderScSelection();
    });

    // Scraper Run Controls
    const buildScConfig = () => ({
      ...scState.config,
      target_url: $('scUrlInput').value.trim(),
      output_format: $('scFormatSelect').value,
      output_path: $('scOutputPath').value.trim(),
      pacing: $('scPacingSelect').value,
      timeout_ms: Number($('scTimeoutSelect').value || 600000),
      auto_resume_otp: $('scAutoResumeOtp').checked,
    });
    $('scTestPageBtn').addEventListener('click', async () => {
      startScTimer(true);
      const res = await api().start_scraper(buildScConfig(), true);
      if (!res.ok) { stopScTimer(true); toast(res.error, 'error'); }
    });
    $('scStartBtn').addEventListener('click', async () => {
      startScTimer(true);
      const res = await api().start_scraper(buildScConfig(), false);
      if (!res.ok) { stopScTimer(true); toast(res.error, 'error'); }
    });
    $('scPauseResumeBtn').addEventListener('click', async () => {
      if (scState.paused) await api().resume_scraper();
      else await api().pause_scraper();
    });
    $('scOtpResumeBtn').addEventListener('click', async () => api().resume_scraper());
    $('scStopBtn').addEventListener('click', async () => api().stop_scraper());

    // Direct Portal-to-Portal Bridge: Send Scraped File -> AutoFill
    $('scSendToAutofillBtn').addEventListener('click', async () => {
      if (!scState.lastOutputPath) return;
      const res = await api().load_data_file(scState.lastOutputPath, '');
      if (!res.ok) return toast(res.error, 'error');
      afState.summary = res.data;
      afState.mapping.fields = {};
      renderAfSummary();
      renderAfMapping();
      switchMode('autofill');
      switchAfTab('map');
      toast(`Loaded ${res.data.file_name} straight into AutoFill Mode!`, 'success');
    });

    // Keyboard Shortcuts: Ctrl+Z / Ctrl+Y / Escape
    window.addEventListener('keydown', (e) => {
      const tag = (e.target && e.target.tagName || '').toLowerCase();
      const inInput = tag === 'input' || tag === 'textarea';
      if (e.key === 'Escape' && pickingActive) {
        cancelActivePick();
        return;
      }
      if (inInput) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !e.shiftKey) {
        e.preventDefault();
        if (activeMode === 'autofill') undoAf();
        else undoSc();
      } else if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === 'y' || (e.shiftKey && e.key.toLowerCase() === 'z'))) {
        e.preventDefault();
        if (activeMode === 'autofill') redoAf();
        else redoSc();
      }
    });
  };

  window.addEventListener('pywebviewready', loadTrBuiltinPresets);
  window.addEventListener('DOMContentLoaded', () => {
    bindEvents();
    renderAfSummary();
    renderAfMapping();
    renderScSelection();
    renderTrAll();
    setTimeout(loadTrBuiltinPresets, 400);
    updateHistoryButtons();
  });
})();
