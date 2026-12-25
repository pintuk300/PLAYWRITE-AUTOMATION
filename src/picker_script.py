"""Injected visual mouse picker, Flash Verify, Table Grab & Smart List Detector JS."""

from __future__ import annotations

PICKER_JS = r"""
(() => {
  const STATE_KEY = '__AFP_PICKER__';
  if (window[STATE_KEY] && window[STATE_KEY].cleanup) {
    window[STATE_KEY].cleanup();
  }

  const isTopFrame = (() => {
    try { return window === window.top; } catch { return false; }
  })();

  const mode = window.__AFP_PICK_MODE__ || 'single'; // 'single' | 'table' | 'list'
  const labelText = window.__AFP_PICK_LABEL__ || 'element';
  const prevSelector = window.__AFP_PICK_PREV_SELECTOR__ || '';
  const queueInfo = window.__AFP_PICK_QUEUE__ || null; // { index, total, can_skip, is_repick }
  const sessionId = window.__AFP_PICK_SESSION__ || 0;

  const isDynamicId = (id) => {
    if (!id || id.length > 60) return true;
    if (/^\d+$/.test(id)) return true;
    if (/[0-9a-f]{8}-[0-9a-f]{4}/i.test(id)) return true;
    if (/^(react|ember|ng|mui|radix|headlessui|:r)/i.test(id)) return true;
    if (/\d{5,}/.test(id)) return true;
    return false;
  };

  const isNoisyClass = (c) => {
    if (!c || c.length >= 32) return true;
    if (/^(active|hover|focus|focus-visible|selected|open|show|ng-|js-|css-|tw-)/.test(c)) return true;
    if (/\d{4,}/.test(c)) return true;
    // Skip common utility/layout classes so selectors stay short & durable
    if (/^(absolute|relative|fixed|sticky|static|flex|inline-flex|grid|block|inline-block|inline|hidden|shrink(-\d+)?|grow(-\d+)?|overflow-\w+|pointer-events-\w+|cursor-\w+|select-\w+|transition(-\w+)?|duration-\d+|ease-\w+)$/.test(c)) return true;
    if (/^(top|left|right|bottom|inset|z|p|px|py|pt|pb|pl|pr|m|mx|my|mt|mb|ml|mr|w|h|min-w|max-w|min-h|max-h|gap|space-x|space-y|rounded|border|bg|text|font|leading|tracking|shadow|opacity)-/.test(c)) return true;
    return false;
  };

  const cssEsc = (s) => {
    try { return CSS.escape(s); } catch { return String(s).replace(/([^a-zA-Z0-9_-])/g, '\\$1'); }
  };

  const isUnique = (selector, target, root) => {
    try {
      const list = (root || document).querySelectorAll(selector);
      return list.length === 1 && list[0] === target;
    } catch {
      return false;
    }
  };

  const isVisibleEl = (el) => {
    if (!el || el.nodeType !== 1) return false;
    try {
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return false;
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0) return false;
      return true;
    } catch {
      return false;
    }
  };

  const getLabelText = (el) => {
    try {
      if (el.id) {
        const lbl = (el.getRootNode() || document).querySelector(`label[for="${cssEsc(el.id)}"]`);
        if (lbl && lbl.innerText) return lbl.innerText.trim().slice(0, 60);
      }
      const parentLbl = el.closest('label');
      if (parentLbl && parentLbl.innerText) return parentLbl.innerText.trim().slice(0, 60);
    } catch {}
    return '';
  };

  const SVG_TAGS = new Set(['svg', 'path', 'circle', 'rect', 'line', 'polyline', 'polygon', 'ellipse', 'g', 'use', 'defs', 'clippath', 'mask']);
  const INTERACTIVE_SEL = 'input:not([type="hidden"]), select, textarea, button, a[href], [contenteditable="true"], [role="button"], [role="textbox"], [role="combobox"], [role="checkbox"], [role="radio"], summary';

  const isInteractive = (el) => {
    if (!el || el.nodeType !== 1) return false;
    try { return el.matches(INTERACTIVE_SEL); } catch { return false; }
  };

  const isFullViewportCover = (el) => {
    if (!el || el.nodeType !== 1) return false;
    const tag = el.tagName.toLowerCase();
    if (tag === 'input' || tag === 'select' || tag === 'textarea' || tag === 'button' || tag === 'a') return false;
    try {
      const r = el.getBoundingClientRect();
      const vw = window.innerWidth || 1;
      const vh = window.innerHeight || 1;
      if (r.width >= vw * 0.9 && r.height >= vh * 0.9) {
        const st = window.getComputedStyle(el);
        const bg = st.backgroundColor || '';
        const isTransparent = bg === 'transparent' || bg === 'rgba(0, 0, 0, 0)';
        if (Number(st.opacity) < 0.05 || (isTransparent && !el.innerText.trim())) return true;
      }
    } catch {}
    return false;
  };

  const isOwnUi = (el) => el && el.closest && el.closest('[data-afp-ui="1"]');

  const climbSmart = (el, allowInteractiveClimb = true) => {
    if (!el || el.nodeType !== 1) return el;
    const tag = el.tagName.toLowerCase();
    if (mode === 'table') {
      return el.closest('table') || el;
    }
    if (!allowInteractiveClimb) return el;

    // 1. Climb out of SVG/icon internals to the real clickable button/link/label
    if (SVG_TAGS.has(tag)) {
      const clickable = el.closest('button, a[href], [role="button"], label, summary');
      if (clickable && !isOwnUi(clickable)) return clickable;
      const svgRoot = el.closest('svg');
      if (svgRoot && svgRoot.parentElement && !isOwnUi(svgRoot.parentElement)) {
        const pTag = svgRoot.parentElement.tagName.toLowerCase();
        if (pTag === 'button' || pTag === 'a' || pTag === 'label') return svgRoot.parentElement;
        return svgRoot;
      }
    }

    // 2. Single-mode (AutoFill): resolve <label> -> its linked form input/select/textarea
    if (mode === 'single') {
      const lbl = el.closest('label');
      if (lbl && !isInteractive(el)) {
        try {
          if (lbl.control && isVisibleEl(lbl.control)) return lbl.control;
          const nested = lbl.querySelector('input:not([type="hidden"]), select, textarea');
          if (nested && isVisibleEl(nested)) return nested;
        } catch {}
      }
      // Small decorative <span> inside a <button> or <a> -> climb to the button/link
      if ((tag === 'span' || tag === 'i' || tag === 'em' || tag === 'strong' || tag === 'small' || tag === 'b') && el.parentElement) {
        const btn = el.closest('button, a[href], [role="button"]');
        if (btn && !isOwnUi(btn)) return btn;
      }
    }

    return el;
  };

  const resolveSmartTarget = (e, fallbackEl) => {
    const rawAlt = !!(e && e.altKey);
    const x = e && typeof e.clientX === 'number' ? e.clientX : null;
    const y = e && typeof e.clientY === 'number' ? e.clientY : null;

    let candidates = [];
    if (x !== null && y !== null && document.elementsFromPoint) {
      try {
        candidates = document.elementsFromPoint(x, y).filter((n) => {
          if (!n || n.nodeType !== 1 || isOwnUi(n)) return false;
          const t = n.tagName.toLowerCase();
          if (t === 'html' || t === 'body' || t === 'script' || t === 'style' || t === 'meta' || t === 'link') return false;
          if (isFullViewportCover(n)) return false;
          return true;
        });
      } catch {}
    }

    if (!candidates.length && e && e.composedPath) {
      candidates = e.composedPath().filter((n) => {
        if (!n || n.nodeType !== 1 || isOwnUi(n)) return false;
        const t = n.tagName.toLowerCase();
        return t !== 'html' && t !== 'body';
      });
    }

    let chosen = candidates[0] || fallbackEl || (e && e.target && e.target.nodeType === 1 ? e.target : null);
    if (!chosen || isOwnUi(chosen)) return null;

    if (!rawAlt && mode === 'single') {
      // If topmost element is a non-interactive container (e.g., modal wrapper / overlay),
      // look through elementsFromPoint for a real input/select/textarea/button directly underneath
      if (!isInteractive(chosen) && !SVG_TAGS.has(chosen.tagName.toLowerCase())) {
        const deeperInteractive = candidates.find((n) => isInteractive(n) && isVisibleEl(n));
        if (deeperInteractive) {
          chosen = deeperInteractive;
        }
      }
    }

    return climbSmart(chosen, !rawAlt);
  };

  const buildShortCss = (el, root) => {
    const scope = root || document;
    const parts = [];
    let cur = el;
    let guard = 0;
    while (cur && cur.nodeType === 1 && guard < 8) {
      guard++;
      const tag = cur.tagName.toLowerCase();
      if (tag === 'html' || tag === 'body') break;
      if (cur.id && !isDynamicId(cur.id)) {
        const sel = `#${cssEsc(cur.id)}`;
        parts.unshift(sel);
        if (isUnique(parts.join(' > '), el, scope)) return parts.join(' > ');
        break;
      }
      let seg = tag;
      const allCls = Array.from(cur.classList || []);
      const cleanCls = allCls.filter((c) => !isNoisyClass(c)).slice(0, 2);
      const fallbackCls = cleanCls.length
        ? cleanCls
        : allCls.filter((c) => c && c.length < 32 && !/\d{4,}/.test(c)).slice(0, 2);
      if (fallbackCls.length) seg += '.' + fallbackCls.map(cssEsc).join('.');
      const parent = cur.parentElement;
      if (parent) {
        const sameTag = Array.from(parent.children).filter((ch) => ch.tagName === cur.tagName);
        if (sameTag.length > 1) {
          const idx = sameTag.indexOf(cur) + 1;
          seg += `:nth-of-type(${idx})`;
        }
      }
      parts.unshift(seg);
      const candidate = parts.join(' > ');
      if (isUnique(candidate, el, scope)) return candidate;
      cur = parent;
    }
    return parts.join(' > ') || el.tagName.toLowerCase();
  };

  const buildLocator = (el) => {
    if (!el || el.nodeType !== 1) return '';
    const rootNode = el.getRootNode();
    const isShadow = rootNode && rootNode instanceof ShadowRoot;
    const root = isShadow ? rootNode : document;
    const tag = el.tagName.toLowerCase();

    const testIdAttrs = ['data-testid', 'data-test', 'data-cy'];
    for (const attr of testIdAttrs) {
      const val = el.getAttribute(attr);
      if (val) {
        const s = `[${attr}="${cssEsc(val)}"]`;
        if (isUnique(s, el, root)) return isShadow ? `${buildLocator(rootNode.host)} >>> ${s}` : s;
      }
    }

    if (el.id && !isDynamicId(el.id)) {
      const s = `#${cssEsc(el.id)}`;
      if (isUnique(s, el, root)) return isShadow ? `${buildLocator(rootNode.host)} >>> ${s}` : s;
    }

    const nameAttr = el.getAttribute('name');
    if (nameAttr) {
      const s = `${tag}[name="${cssEsc(nameAttr)}"]`;
      if (isUnique(s, el, root)) return isShadow ? `${buildLocator(rootNode.host)} >>> ${s}` : s;
    }

    const aria = el.getAttribute('aria-label');
    if (aria) {
      const s = `${tag}[aria-label="${cssEsc(aria)}"]`;
      if (isUnique(s, el, root)) return isShadow ? `${buildLocator(rootNode.host)} >>> ${s}` : s;
    }

    const ph = el.getAttribute('placeholder');
    if (ph) {
      const s = `${tag}[placeholder="${cssEsc(ph)}"]`;
      if (isUnique(s, el, root)) return isShadow ? `${buildLocator(rootNode.host)} >>> ${s}` : s;
    }

    const autoComp = el.getAttribute('autocomplete');
    if (autoComp && autoComp !== 'off' && autoComp !== 'on' && (tag === 'input' || tag === 'select' || tag === 'textarea')) {
      const s = `${tag}[autocomplete="${cssEsc(autoComp)}"]`;
      if (isUnique(s, el, root)) return isShadow ? `${buildLocator(rootNode.host)} >>> ${s}` : s;
    }

    const css = buildShortCss(el, root);
    return isShadow ? `${buildLocator(rootNode.host)} >>> ${css}` : css;
  };

  const generalizeSelector = (el1, el2) => {
    const pathFrom = (el) => {
      const arr = [];
      let cur = el;
      while (cur && cur.nodeType === 1 && cur.tagName.toLowerCase() !== 'body') {
        arr.unshift(cur);
        cur = cur.parentElement;
      }
      return arr;
    };
    const p1 = pathFrom(el1);
    const p2 = el2 ? pathFrom(el2) : null;

    if (p2 && p1.length === p2.length) {
      const parts = [];
      for (let i = 0; i < p1.length; i++) {
        const a = p1[i], b = p2[i];
        const tag = a.tagName.toLowerCase();
        if (a === b) {
          if (a.id && !isDynamicId(a.id)) parts.push(`#${cssEsc(a.id)}`);
          else {
            const cls = Array.from(a.classList || []).filter((c) => !isNoisyClass(c)).slice(0, 2);
            parts.push(cls.length ? `${tag}.${cls.map(cssEsc).join('.')}` : tag);
          }
        } else {
          const commonCls = Array.from(a.classList || []).filter((c) => b.classList.contains(c) && !isNoisyClass(c)).slice(0, 2);
          parts.push(commonCls.length ? `${tag}.${commonCls.map(cssEsc).join('.')}` : tag);
        }
      }
      const joined = parts.join(' > ');
      try {
        const matched = document.querySelectorAll(joined);
        if (matched.length >= 2) return { selector: joined, count: matched.length };
      } catch {}
    }

    // Single-click auto-repeating pattern detector
    let cur = el1;
    const suffix = [];
    for (let depth = 0; depth < 6 && cur && cur.parentElement; depth++) {
      const tag = cur.tagName.toLowerCase();
      const cls = Array.from(cur.classList || []).filter((c) => !isNoisyClass(c)).slice(0, 2);
      const seg = cls.length ? `${tag}.${cls.map(cssEsc).join('.')}` : tag;
      suffix.unshift(seg);

      const parent = cur.parentElement;
      const sameSiblings = Array.from(parent.children).filter((ch) => ch.tagName === cur.tagName);
      if (sameSiblings.length >= 2 && depth >= 0) {
        const pTag = parent.tagName.toLowerCase();
        let pSel = '';
        if (parent.id && !isDynamicId(parent.id)) pSel = `#${cssEsc(parent.id)}`;
        else {
          const pCls = Array.from(parent.classList || []).filter((c) => !isNoisyClass(c)).slice(0, 2);
          pSel = pCls.length ? `${pTag}.${pCls.map(cssEsc).join('.')}` : pTag;
        }
        const cand = `${pSel} > ${suffix.join(' > ')}`;
        try {
          const matched = document.querySelectorAll(cand);
          if (matched.length >= 2) return { selector: cand, count: matched.length };
        } catch {}
      }
      cur = parent;
    }

    // Fallback to class-only selector if multiple match
    const tag = el1.tagName.toLowerCase();
    const cls = Array.from(el1.classList || []).filter((c) => !isNoisyClass(c)).slice(0, 2);
    if (cls.length) {
      const cand = `${tag}.${cls.map(cssEsc).join('.')}`;
      try {
        const matched = document.querySelectorAll(cand);
        if (matched.length >= 2) return { selector: cand, count: matched.length };
      } catch {}
    }

    const single = buildLocator(el1);
    return { selector: single, count: 1 };
  };

  const detectInputType = (el) => {
    const tag = el.tagName.toLowerCase();
    if (tag === 'select') return 'select';
    if (tag === 'textarea') return 'textarea';
    if (tag === 'button' || tag === 'a') return 'click';
    if (tag === 'input') {
      const t = (el.getAttribute('type') || 'text').toLowerCase();
      if (t === 'checkbox') return 'checkbox';
      if (t === 'radio') return 'radio';
      if (t === 'date') return 'date';
      if (t === 'file') return 'file';
      if (t === 'submit' || t === 'button' || t === 'reset') return 'click';
      return 'text';
    }
    const role = (el.getAttribute('role') || '').toLowerCase();
    if (role === 'combobox' || role === 'listbox') return 'select';
    if (role === 'checkbox') return 'checkbox';
    if (role === 'radio') return 'radio';
    if (role === 'textbox' || el.isContentEditable) return 'text';
    return 'click';
  };

  // Prevent any follow-up mousedown/pointerup/mouseup/click/submit on the page right after picking
  const installPostPickGuard = () => {
    const guardEvents = ['mousedown', 'pointerup', 'mouseup', 'click', 'auxclick', 'contextmenu', 'submit'];
    const swallow = (ev) => {
      if (isOwnUi(ev.target)) return;
      ev.preventDefault();
      ev.stopPropagation();
      ev.stopImmediatePropagation();
    };
    guardEvents.forEach((evt) => window.addEventListener(evt, swallow, { capture: true, passive: false }));
    setTimeout(() => {
      guardEvents.forEach((evt) => window.removeEventListener(evt, swallow, true));
    }, 450);
  };

  // Inject minimal cursor style while picking
  const cursorStyle = document.createElement('style');
  cursorStyle.setAttribute('data-afp-ui', '1');
  cursorStyle.textContent = '* { cursor: crosshair !important; } [data-afp-ui="1"] button { cursor: pointer !important; }';

  // Instant zero-lag hover overlay box
  const overlayBox = document.createElement('div');
  overlayBox.setAttribute('data-afp-ui', '1');
  overlayBox.style.cssText = 'position:fixed;pointer-events:none;z-index:2147483645;border:2px solid #0EA5E9;background:rgba(14,165,233,0.14);border-radius:4px;box-shadow:0 0 0 1px rgba(15,23,42,0.45),0 0 14px rgba(14,165,233,0.45);display:none;';

  // Previous selector indicator when Re-Picking
  const prevBox = document.createElement('div');
  prevBox.setAttribute('data-afp-ui', '1');
  prevBox.style.cssText = 'position:fixed;pointer-events:none;z-index:2147483644;border:2px dashed #F59E0B;background:rgba(245,158,11,0.08);border-radius:4px;display:none;';

  const badge = document.createElement('div');
  badge.setAttribute('data-afp-ui', '1');
  badge.style.cssText = 'position:fixed;pointer-events:none;z-index:2147483646;background:#0F172A;color:#38BDF8;border:1px solid #38BDF8;font:600 12px/1.3 system-ui,-apple-system,sans-serif;padding:3px 9px;border-radius:6px;box-shadow:0 4px 12px rgba(0,0,0,0.45);white-space:nowrap;max-width:340px;overflow:hidden;text-overflow:ellipsis;display:none;';

  let banner = null;
  let msgSpan = null;
  let skipBtn = null;
  let cancelBtn = null;

  if (isTopFrame) {
    banner = document.createElement('div');
    banner.setAttribute('data-afp-ui', '1');
    banner.style.cssText = 'position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:2147483647;display:flex;align-items:center;gap:10px;background:rgba(15,23,42,0.96);color:#F8FAFC;border:1px solid rgba(56,189,248,0.85);padding:8px 12px 8px 14px;border-radius:999px;font:600 13px/1.2 system-ui,-apple-system,sans-serif;box-shadow:0 10px 28px rgba(0,0,0,0.55);max-width:94vw;flex-wrap:nowrap;';

    if (queueInfo && queueInfo.total > 1) {
      const qPill = document.createElement('span');
      qPill.textContent = `${queueInfo.index}/${queueInfo.total}`;
      qPill.style.cssText = 'background:#205AC8;color:#fff;padding:3px 9px;border-radius:999px;font:700 12px system-ui,sans-serif;white-space:nowrap;flex-shrink:0;';
      banner.appendChild(qPill);
    }

    const actionWord = queueInfo && queueInfo.is_repick ? 'Re-Pick' : 'Pick';
    const modeHint = mode === 'table'
      ? 'Click anywhere inside the HTML Table'
      : mode === 'list'
        ? `${actionWord} "${labelText}" (1 click auto-detects repeating items)`
        : `${actionWord} "${labelText}" — 1 click on page`;

    msgSpan = document.createElement('span');
    msgSpan.textContent = modeHint;
    msgSpan.style.cssText = 'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:52vw;';
    banner.appendChild(msgSpan);

    if (queueInfo && queueInfo.can_skip) {
      skipBtn = document.createElement('button');
      skipBtn.type = 'button';
      skipBtn.textContent = 'Skip';
      skipBtn.style.cssText = 'cursor:pointer;background:#334155;color:#F8FAFC;border:1px solid #64748B;border-radius:999px;padding:5px 11px;font:600 12px system-ui,sans-serif;white-space:nowrap;flex-shrink:0;';
      banner.appendChild(skipBtn);
    }

    cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.textContent = 'Cancel (Esc)';
    cancelBtn.style.cssText = 'cursor:pointer;background:#EF4444;color:#fff;border:none;border-radius:999px;padding:5px 11px;font:600 12px system-ui,sans-serif;white-space:nowrap;flex-shrink:0;';
    banner.appendChild(cancelBtn);
  }

  document.documentElement.appendChild(cursorStyle);
  document.documentElement.appendChild(prevBox);
  document.documentElement.appendChild(overlayBox);
  document.documentElement.appendChild(badge);
  if (banner) document.documentElement.appendChild(banner);

  let currentTarget = null;
  let lastPointerX = null;
  let lastPointerY = null;
  let done = false;

  const updatePrevBox = () => {
    if (!prevSelector || mode === 'list') {
      prevBox.style.display = 'none';
      return;
    }
    try {
      const prevEl = document.querySelector(prevSelector);
      if (prevEl && isVisibleEl(prevEl)) {
        const pr = prevEl.getBoundingClientRect();
        prevBox.style.display = 'block';
        prevBox.style.left = `${pr.left - 2}px`;
        prevBox.style.top = `${pr.top - 2}px`;
        prevBox.style.width = `${Math.max(4, pr.width + 4)}px`;
        prevBox.style.height = `${Math.max(4, pr.height + 4)}px`;
        return;
      }
    } catch {}
    prevBox.style.display = 'none';
  };

  updatePrevBox();

  const flashMulti = (selector, color) => {
    try {
      const els = Array.from(document.querySelectorAll(selector));
      if (!els.length) return;
      const key = '__AFP_FLASH__';
      if (window[key] && typeof window[key].clear === 'function') window[key].clear();

      const styleId = 'afp-flash-keyframes';
      if (!document.getElementById(styleId)) {
        const st = document.createElement('style');
        st.id = styleId;
        st.setAttribute('data-afp-flash', '1');
        st.textContent = '@keyframes afpFlashFade { 0%, 60% { opacity: 1; } 100% { opacity: 0; visibility: hidden; } }';
        document.documentElement.appendChild(st);
      }

      const nodes = [];
      const col = color || '#10B981';
      els.slice(0, 40).forEach((el) => {
        const r = el.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) return;
        const box = document.createElement('div');
        box.setAttribute('data-afp-flash', '1');
        box.style.cssText = `position:fixed;pointer-events:none;z-index:2147483646;left:${r.left - 2}px;top:${r.top - 2}px;width:${Math.max(4, r.width + 4)}px;height:${Math.max(4, r.height + 4)}px;border:2.5px solid ${col};background:rgba(16,185,129,0.18);border-radius:5px;box-shadow:0 0 14px rgba(16,185,129,0.55);animation:afpFlashFade 1.1s ease-out forwards;`;
        document.documentElement.appendChild(box);
        nodes.push({ el, box });
      });

      let timer = null;
      const clear = () => {
        if (timer) { clearTimeout(timer); timer = null; }
        nodes.forEach((n) => { try { n.box.remove(); } catch {} });
        window.removeEventListener('scroll', reposition, true);
        window.removeEventListener('resize', reposition, true);
        if (window[key] && window[key].clear === clear) window[key] = null;
      };
      const reposition = () => {
        nodes.forEach(({ el, box }) => {
          try {
            const r = el.getBoundingClientRect();
            box.style.left = `${r.left - 2}px`;
            box.style.top = `${r.top - 2}px`;
            box.style.width = `${Math.max(4, r.width + 4)}px`;
            box.style.height = `${Math.max(4, r.height + 4)}px`;
          } catch {}
        });
      };
      window.addEventListener('scroll', reposition, { capture: true, passive: true });
      window.addEventListener('resize', reposition, { capture: true, passive: true });
      timer = setTimeout(clear, 1150);
      window[key] = { clear, timer };
    } catch {}
  };

  const paintOverlay = (target) => {
    if (!target || !isVisibleEl(target)) {
      overlayBox.style.display = 'none';
      badge.style.display = 'none';
      return;
    }
    const rect = target.getBoundingClientRect();
    const interactive = isInteractive(target);
    const color = interactive ? '#10B981' : '#0EA5E9';
    const bg = interactive ? 'rgba(16,185,129,0.16)' : 'rgba(14,165,233,0.14)';

    overlayBox.style.display = 'block';
    overlayBox.style.borderColor = color;
    overlayBox.style.background = bg;
    overlayBox.style.boxShadow = `0 0 0 1px rgba(15,23,42,0.45), 0 0 14px ${interactive ? 'rgba(16,185,129,0.5)' : 'rgba(14,165,233,0.45)'}`;
    overlayBox.style.left = `${rect.left}px`;
    overlayBox.style.top = `${rect.top}px`;
    overlayBox.style.width = `${Math.max(4, rect.width)}px`;
    overlayBox.style.height = `${Math.max(4, rect.height)}px`;

    const tag = target.tagName.toLowerCase();
    const idPart = target.id && !isDynamicId(target.id) ? `#${target.id}` : '';
    const namePart = target.getAttribute('name') ? `[name=${target.getAttribute('name')}]` : '';
    const detected = mode === 'single' ? detectInputType(target) : mode;
    const hintTag = mode === 'single' ? (interactive ? ` • ${detected}` : ' • container') : '';
    badge.textContent = `<${tag}>${idPart}${namePart}${hintTag}`;
    badge.style.color = interactive ? '#6EE7B7' : '#38BDF8';
    badge.style.borderColor = color;
    badge.style.display = 'block';
    const topPos = rect.top > 30 ? rect.top - 28 : rect.bottom + 4;
    badge.style.left = `${Math.max(4, Math.min(rect.left, window.innerWidth - 344))}px`;
    badge.style.top = `${Math.max(4, Math.min(topPos, window.innerHeight - 30))}px`;
  };

  const cleanup = () => {
    done = true;
    window.removeEventListener('pointermove', onMove, true);
    window.removeEventListener('pointerdown', onPickDown, true);
    window.removeEventListener('mousedown', onPickDown, true);
    window.removeEventListener('pointerup', onSwallow, true);
    window.removeEventListener('mouseup', onSwallow, true);
    window.removeEventListener('click', onSwallow, true);
    window.removeEventListener('keydown', onKey, true);
    window.removeEventListener('scroll', onScrollOrResize, true);
    window.removeEventListener('resize', onScrollOrResize, true);
    cursorStyle.remove();
    prevBox.remove();
    overlayBox.remove();
    badge.remove();
    if (banner) banner.remove();
    if (window[STATE_KEY]) window[STATE_KEY].active = false;
  };

  const sendResult = (payload) => {
    const data = Object.assign({ session_id: sessionId }, payload);
    try {
      if (typeof window.__afp_pick_result === 'function') {
        window.__afp_pick_result(data);
      }
    } catch {}
  };

  const onMove = (e) => {
    if (done) return;
    lastPointerX = e.clientX;
    lastPointerY = e.clientY;
    let target = resolveSmartTarget(e, currentTarget);
    if (!target || isOwnUi(target)) return;
    if (mode === 'table') {
      const tbl = target.closest('table');
      if (tbl && !isOwnUi(tbl)) target = tbl;
    }
    currentTarget = target;
    paintOverlay(target);
  };

  const onScrollOrResize = () => {
    if (done) return;
    updatePrevBox();
    if (lastPointerX !== null && lastPointerY !== null) {
      const target = resolveSmartTarget({ clientX: lastPointerX, clientY: lastPointerY, altKey: false }, currentTarget);
      if (target) {
        currentTarget = target;
        paintOverlay(target);
        return;
      }
    }
    if (currentTarget) paintOverlay(currentTarget);
  };

  const onSwallow = (e) => {
    if (isOwnUi(e.target)) return;
    e.preventDefault();
    e.stopPropagation();
    e.stopImmediatePropagation();
  };

  const commitPick = (rawTarget) => {
    if (done || !rawTarget) return;

    if (mode === 'table') {
      const table = rawTarget.closest('table');
      if (!table) {
        if (msgSpan) msgSpan.textContent = 'No <table> found here — click inside a table or press Esc';
        return;
      }
      const sel = buildLocator(table);
      // Extract headers & row_count instantly on-click (no slow extra IPC call!)
      const cleanTxt = (s) => String(s || '').replace(/\s+/g, ' ').trim();
      const directRows = [];
      for (const ch of Array.from(table.children || [])) {
        if (ch.tagName === 'TR') directRows.push(ch);
        else if (ch.tagName === 'THEAD' || ch.tagName === 'TBODY' || ch.tagName === 'TFOOT') {
          for (const sub of Array.from(ch.children || [])) {
            if (sub.tagName === 'TR') directRows.push(sub);
          }
        }
      }
      const getCells = (tr) => Array.from(tr.children || []).filter(el => el.tagName === 'TH' || el.tagName === 'TD');
      let hRow = null, maxTh = 0;
      for (const tr of directRows) {
        const thCnt = getCells(tr).filter(c => c.tagName === 'TH').length;
        if (thCnt > maxTh) { maxTh = thCnt; hRow = tr; }
      }
      if (!hRow || maxTh < 2) hRow = directRows.find(tr => getCells(tr).length >= 3) || directRows[0];
      const headers = hRow ? getCells(hRow).map((c, i) => cleanTxt(c.innerText) || `Column_${i + 1}`) : [];
      const rowCount = directRows.filter(tr => tr !== hRow && getCells(tr).filter(c => c.tagName === 'TD').length >= 2).length;
      done = true;
      installPostPickGuard();
      flashMulti(sel, '#10B981');
      cleanup();
      sendResult({ status: 'picked', mode: 'table', selector: sel, tag: 'table', headers, row_count: rowCount });
      return;
    }

    if (mode === 'list') {
      const prevEl = prevSelector ? (() => { try { return document.querySelector(prevSelector); } catch { return null; } })() : null;
      const gen = generalizeSelector(rawTarget, prevEl && prevEl !== rawTarget ? prevEl : null);
      done = true;
      installPostPickGuard();
      flashMulti(gen.selector, '#10B981');
      cleanup();
      sendResult({
        status: 'picked',
        mode: 'list',
        selector: gen.selector,
        count: gen.count,
        tag: rawTarget.tagName.toLowerCase(),
        sample_text: (rawTarget.innerText || rawTarget.getAttribute('href') || rawTarget.getAttribute('src') || '').trim().slice(0, 120),
        sample_href: rawTarget.getAttribute('href') || (rawTarget.closest('a') ? rawTarget.closest('a').getAttribute('href') : '') || '',
        sample_src: rawTarget.getAttribute('src') || (rawTarget.querySelector('img') ? rawTarget.querySelector('img').getAttribute('src') : '') || '',
      });
      return;
    }

    const sel = buildLocator(rawTarget);
    const result = {
      status: 'picked',
      mode: 'single',
      selector: sel,
      tag: rawTarget.tagName.toLowerCase(),
      action_type: detectInputType(rawTarget),
      label: getLabelText(rawTarget) || rawTarget.getAttribute('aria-label') || rawTarget.getAttribute('placeholder') || '',
      sample_text: (rawTarget.innerText || rawTarget.value || '').trim().slice(0, 80),
    };
    done = true;
    installPostPickGuard();
    flashMulti(sel, '#10B981');
    cleanup();
    sendResult(result);
  };

  // Instant 1-click capture on pointerdown / mousedown (left-click only)
  const onPickDown = (e) => {
    if (done) return;
    if (isOwnUi(e.target)) return;
    if (typeof e.button === 'number' && e.button !== 0) return; // ignore right/middle click
    e.preventDefault();
    e.stopPropagation();
    e.stopImmediatePropagation();

    const target = resolveSmartTarget(e, currentTarget);
    if (!target) return;
    commitPick(target);
  };

  const onKey = (e) => {
    if (done) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      cleanup();
      sendResult({ status: 'cancelled' });
    }
  };

  if (cancelBtn) {
    cancelBtn.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      e.stopPropagation();
      installPostPickGuard();
      cleanup();
      sendResult({ status: 'cancelled' });
    }, { capture: true });
    cancelBtn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
    }, { capture: true });
  }

  if (skipBtn) {
    skipBtn.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      e.stopPropagation();
      installPostPickGuard();
      cleanup();
      sendResult({ status: 'skipped' });
    }, { capture: true });
    skipBtn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
    }, { capture: true });
  }

  window.addEventListener('pointermove', onMove, { capture: true, passive: true });
  window.addEventListener('pointerdown', onPickDown, { capture: true, passive: false });
  window.addEventListener('mousedown', onPickDown, { capture: true, passive: false });
  window.addEventListener('pointerup', onSwallow, { capture: true, passive: false });
  window.addEventListener('mouseup', onSwallow, { capture: true, passive: false });
  window.addEventListener('click', onSwallow, { capture: true, passive: false });
  window.addEventListener('keydown', onKey, { capture: true, passive: false });
  window.addEventListener('scroll', onScrollOrResize, { capture: true, passive: true });
  window.addEventListener('resize', onScrollOrResize, { capture: true, passive: true });

  window[STATE_KEY] = { active: true, cleanup, sessionId };
  return true;
})();
"""

FLASH_JS = r"""
((selector) => {
  const FLASH_KEY = '__AFP_FLASH__';
  if (window[FLASH_KEY] && typeof window[FLASH_KEY].clear === 'function') {
    window[FLASH_KEY].clear();
  }
  // Remove any orphaned flash overlay elements immediately
  document.querySelectorAll('[data-afp-flash="1"]').forEach((n) => {
    try { n.remove(); } catch {}
  });

  const queryAllDeep = (sel, root = document) => {
    if (sel.includes('>>>')) {
      const parts = sel.split('>>>').map(p => p.trim()).filter(Boolean);
      let roots = [root];
      for (let i = 0; i < parts.length; i++) {
        const next = [];
        for (const r of roots) {
          try {
            const found = r.querySelectorAll(parts[i]);
            found.forEach(el => next.push(i < parts.length - 1 ? (el.shadowRoot || el) : el));
          } catch {}
        }
        roots = next;
      }
      return roots;
    }
    try { return Array.from(root.querySelectorAll(sel)); } catch { return []; }
  };

  const els = queryAllDeep(selector);
  if (!els.length) return { ok: false, count: 0 };

  try { els[0].scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' }); } catch {}

  const st = document.createElement('style');
  st.setAttribute('data-afp-flash', '1');
  st.textContent = '@keyframes afpFlashPulse { 0% { opacity: 1; transform: scale(1); } 55% { opacity: 1; transform: scale(1.01); } 100% { opacity: 0; visibility: hidden; transform: scale(1); } }';
  document.documentElement.appendChild(st);

  const items = [];
  els.slice(0, 40).forEach((el, idx) => {
    const r = el.getBoundingClientRect();
    const box = document.createElement('div');
    box.setAttribute('data-afp-flash', '1');
    box.style.cssText = 'position:fixed;pointer-events:none;z-index:2147483646;border:3px solid #10B981;background:rgba(16,185,129,0.20);border-radius:6px;box-shadow:0 0 18px rgba(16,185,129,0.65);animation:afpFlashPulse 1.45s ease-out forwards;';
    box.style.left = `${r.left - 3}px`;
    box.style.top = `${r.top - 3}px`;
    box.style.width = `${Math.max(8, r.width + 6)}px`;
    box.style.height = `${Math.max(8, r.height + 6)}px`;
    document.documentElement.appendChild(box);

    let lbl = null;
    if (idx === 0) {
      lbl = document.createElement('div');
      lbl.setAttribute('data-afp-flash', '1');
      lbl.textContent = els.length > 1 ? `Matched ${els.length} elements` : `Matched: <${el.tagName.toLowerCase()}>`;
      lbl.style.cssText = 'position:fixed;pointer-events:none;z-index:2147483647;background:#065F46;color:#ECFDF5;border:1px solid #34D399;font:600 12px/1.2 system-ui,-apple-system,sans-serif;padding:3px 9px;border-radius:999px;box-shadow:0 4px 12px rgba(0,0,0,0.35);white-space:nowrap;animation:afpFlashPulse 1.45s ease-out forwards;';
      document.documentElement.appendChild(lbl);
    }
    items.push({ el, box, lbl });
  });

  const reposition = () => {
    items.forEach(({ el, box, lbl }) => {
      try {
        const r = el.getBoundingClientRect();
        box.style.left = `${r.left - 3}px`;
        box.style.top = `${r.top - 3}px`;
        box.style.width = `${Math.max(8, r.width + 6)}px`;
        box.style.height = `${Math.max(8, r.height + 6)}px`;
        if (lbl) {
          const topPos = r.top > 30 ? r.top - 28 : r.bottom + 6;
          lbl.style.left = `${Math.max(6, Math.min(r.left, window.innerWidth - 200))}px`;
          lbl.style.top = `${Math.max(6, Math.min(topPos, window.innerHeight - 28))}px`;
        }
      } catch {}
    });
  };
  reposition();

  // Track smooth scroll for the first 450ms so the highlight lands cleanly on target
  const trackStart = performance.now();
  let rafId = 0;
  const track = () => {
    reposition();
    if (performance.now() - trackStart < 450) {
      rafId = requestAnimationFrame(track);
    }
  };
  rafId = requestAnimationFrame(track);

  let cleared = false;
  let timer = null;
  const clear = () => {
    if (cleared) return;
    cleared = true;
    if (timer) { clearTimeout(timer); timer = null; }
    if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
    window.removeEventListener('scroll', reposition, true);
    window.removeEventListener('resize', reposition, true);
    window.removeEventListener('pagehide', clear, true);
    window.removeEventListener('beforeunload', clear, true);
    try { st.remove(); } catch {}
    items.forEach(({ box, lbl }) => {
      try { box.remove(); } catch {}
      try { if (lbl) lbl.remove(); } catch {}
    });
    if (window[FLASH_KEY] && window[FLASH_KEY].clear === clear) {
      window[FLASH_KEY] = null;
    }
  };

  window.addEventListener('scroll', reposition, { capture: true, passive: true });
  window.addEventListener('resize', reposition, { capture: true, passive: true });
  window.addEventListener('pagehide', clear, { capture: true });
  window.addEventListener('beforeunload', clear, { capture: true });
  timer = setTimeout(clear, 1500);
  window[FLASH_KEY] = { clear };

  return { ok: true, count: els.length };
})
"""

EXTRACT_TABLE_JS = r"""
((selector) => {
  const table = document.querySelector(selector);
  if (!table) return { headers: [], rows: [] };

  const clean = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  let headers = [];
  const theadRow = table.querySelector('thead tr');
  const allRows = Array.from(table.querySelectorAll('tr'));

  if (theadRow) {
    headers = Array.from(theadRow.querySelectorAll('th, td')).map((c, i) => clean(c.innerText) || `Col_${i + 1}`);
  } else if (allRows.length) {
    const firstCells = Array.from(allRows[0].querySelectorAll('th, td'));
    headers = firstCells.map((c, i) => clean(c.innerText) || `Col_${i + 1}`);
  }

  // Deduplicate header names
  const seen = {};
  headers = headers.map((h, i) => {
    let name = h || `Col_${i + 1}`;
    if (seen[name] !== undefined) {
      seen[name]++;
      name = `${name}_${seen[name]}`;
    } else {
      seen[name] = 0;
    }
    return name;
  });

  const bodyRows = table.querySelectorAll('tbody tr').length
    ? Array.from(table.querySelectorAll('tbody tr'))
    : allRows.slice(theadRow ? 0 : 1);

  const rows = [];
  for (const tr of bodyRows) {
    const cells = Array.from(tr.querySelectorAll('td, th'));
    if (!cells.length) continue;
    const obj = {};
    let hasData = false;
    cells.forEach((cell, idx) => {
      const key = headers[idx] || `Col_${idx + 1}`;
      if (!headers[idx]) headers[idx] = key;
      const val = clean(cell.innerText);
      if (val) hasData = true;
      obj[key] = val;
    });
    if (hasData) rows.push(obj);
  }
  return { headers, rows };
})
"""

EXTRACT_LIST_JS = r"""
((columns) => {
  const clean = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const colValues = columns.map(col => {
    let els = [];
    try { els = Array.from(document.querySelectorAll(col.selector)); } catch { els = []; }
    const vals = els.map(el => {
      const et = (col.extract_type || 'text').toLowerCase();
      if (et === 'link' || et === 'href') {
        const a = el.tagName === 'A' ? el : el.closest('a') || el.querySelector('a');
        return a ? (a.href || a.getAttribute('href') || '') : '';
      }
      if (et === 'image' || et === 'src') {
        const img = el.tagName === 'IMG' ? el : el.querySelector('img');
        return img ? (img.currentSrc || img.src || img.getAttribute('src') || '') : '';
      }
      if (et === 'attr' && col.attr_name) {
        return el.getAttribute(col.attr_name) || '';
      }
      return clean(el.innerText || el.textContent || el.value || '');
    });
    return { name: col.name, vals };
  });

  const maxLen = colValues.reduce((m, c) => Math.max(m, c.vals.length), 0);
  const rows = [];
  for (let i = 0; i < maxLen; i++) {
    const obj = {};
    let hasAny = false;
    for (const c of colValues) {
      const v = i < c.vals.length ? c.vals[i] : '';
      if (v) hasAny = true;
      obj[c.name] = v;
    }
    if (hasAny) rows.push(obj);
  }
  return { headers: columns.map(c => c.name), rows, counts: Object.fromEntries(colValues.map(c => [c.name, c.vals.length])) };
})
"""

DETECT_OTP_CAPTCHA_JS = r"""
(() => {
  const isVisible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 12 && r.height > 12;
  };

  const selectors = [
    'iframe[src*="recaptcha"]',
    'iframe[src*="hcaptcha"]',
    'iframe[src*="turnstile"]',
    '.g-recaptcha',
    '.h-captcha',
    '.cf-turnstile',
    'img[id*="captcha" i]',
    'img[src*="captcha" i]',
    'img[alt*="captcha" i]',
    'input[name*="captcha" i]',
    'input[id*="captcha" i]',
    'input[placeholder*="captcha" i]',
    'input[name*="otp" i]',
    'input[id*="otp" i]',
    'input[placeholder*="otp" i]',
    'input[aria-label*="otp" i]',
    'input[placeholder*="verification code" i]',
    'input[placeholder*="one-time" i]',
  ];

  for (const sel of selectors) {
    try {
      const found = document.querySelectorAll(sel);
      for (const el of found) {
        if (isVisible(el)) {
          return { detected: true, kind: sel.includes('otp') || sel.includes('code') || sel.includes('one-time') ? 'OTP' : 'CAPTCHA', match: sel };
        }
      }
    } catch {}
  }

  const bodyText = (document.body && document.body.innerText || '').toLowerCase();
  const phrases = ['enter otp', 'verify mobile', 'one-time password', 'enter verification code', 'enter captcha', 'security code'];
  for (const p of phrases) {
    if (bodyText.includes(p)) {
      return { detected: true, kind: p.includes('captcha') || p.includes('security') ? 'CAPTCHA' : 'OTP', match: p };
    }
  }
  return { detected: false, kind: '', match: '' };
})
"""

DOM_SIGNATURE_JS = r"""
(() => {
  const text = (document.body && document.body.innerText || '').replace(/\s+/g, ' ').trim();
  const url = location.href;
  const h = text.length + ':' + text.slice(0, 1200) + ':' + text.slice(-400);
  let hash = 0;
  for (let i = 0; i < h.length; i++) {
    hash = ((hash << 5) - hash) + h.charCodeAt(i);
    hash |= 0;
  }
  return { url, len: text.length, sig: String(hash) };
})
"""

DETECT_SUBMIT_BUTTON_JS = r"""
(() => {
  const isVisible = (el) => {
    if (!el || el.nodeType !== 1) return false;
    try {
      if (el.disabled) return false;
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0) return false;
      const r = el.getBoundingClientRect();
      return r.width > 12 && r.height > 12;
    } catch {
      return false;
    }
  };

  // High-confidence: explicit submit inputs/buttons
  const explicit = Array.from(document.querySelectorAll('button[type="submit"], input[type="submit"]')).filter(isVisible);
  for (const el of explicit) {
    const label = (el.innerText || el.value || el.getAttribute('aria-label') || 'Submit').replace(/\s+/g, ' ').trim().slice(0, 40);
    return { found: true, label, tag: el.tagName.toLowerCase(), reason: 'type="submit"' };
  }

  // Secondary: visible button/role=button inside a form or with clear submit/save wording
  const rx = /^(submit|save|register|apply|send|confirm|create|update|complete|finish|save\s*&\s*continue|save\s+changes|submit\s+form|next|proceed)(\b|[\s!.]|$)/i;
  const btns = Array.from(document.querySelectorAll('form button, form input[type="button"], button, [role="button"]')).filter(isVisible);
  for (const el of btns) {
    const label = (el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
    if (!label || label.length > 40) continue;
    if (rx.test(label)) {
      return { found: true, label, tag: el.tagName.toLowerCase(), reason: 'button text' };
    }
  }
  return { found: false, label: '', tag: '', reason: '' };
})
"""
