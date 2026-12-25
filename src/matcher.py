"""Offline Hindi (Devanagari) <-> English phonetic matcher & safe conditional rule evaluator.

Pure Python stdlib only (zero external dependencies, zero network calls).
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

# Devanagari Unicode ranges & mappings
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_RE = re.compile(r"[A-Za-z]")

_INDEP_VOWELS: dict[str, str] = {
    "अ": "a",
    "आ": "aa",
    "इ": "i",
    "ई": "ee",
    "उ": "u",
    "ऊ": "oo",
    "ऋ": "ri",
    "ॠ": "ri",
    "ऌ": "l",
    "ए": "e",
    "ऐ": "ai",
    "ओ": "o",
    "औ": "au",
    "ऑ": "o",
    "ऍ": "e",
}

_MATRAS: dict[str, str] = {
    "ा": "aa",
    "ि": "i",
    "ी": "ee",
    "ु": "u",
    "ू": "oo",
    "ृ": "ri",
    "ॄ": "ri",
    "े": "e",
    "ै": "ai",
    "ो": "o",
    "ौ": "au",
    "ॉ": "o",
    "ॅ": "e",
}

_CONSONANTS: dict[str, str] = {
    "क": "k",
    "ख": "kh",
    "ग": "g",
    "घ": "gh",
    "ङ": "n",
    "च": "ch",
    "छ": "chh",
    "ज": "j",
    "झ": "jh",
    "ञ": "n",
    "ट": "t",
    "ठ": "th",
    "ड": "d",
    "ढ": "dh",
    "ण": "n",
    "त": "t",
    "थ": "th",
    "द": "d",
    "ध": "dh",
    "न": "n",
    "प": "p",
    "फ": "ph",
    "ब": "b",
    "भ": "bh",
    "म": "m",
    "य": "y",
    "र": "r",
    "ल": "l",
    "ळ": "l",
    "व": "v",
    "श": "sh",
    "ष": "sh",
    "स": "s",
    "ह": "h",
    # Nukta precomposed forms
    "क़": "q",
    "ख़": "kh",
    "ग़": "g",
    "ज़": "z",
    "ड़": "r",
    "ढ़": "rh",
    "फ़": "f",
    "य़": "y",
}

_NUKTA_MAP: dict[str, str] = {
    "क": "q",
    "ख": "kh",
    "ग": "g",
    "ज": "z",
    "ड": "r",
    "ढ": "rh",
    "फ": "f",
    "य": "y",
}

_HALANT = "्"
_NUKTA = "़"
_NASALS = {"ं", "ँ"}
_VISARGA = "ः"

# Common Indian name/title noise words ignored only as secondary tie-breaker? No — keep surnames!
# Only strip punctuation & collapse spaces.
_STRIP_PUNCT_RE = re.compile(r"[^a-z0-9\s]")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Common honorifics stripped during matching (never alters displayed/submitted text)
_HONORIFICS = frozenset({"shri", "sri", "mr", "mrs", "ms", "smt", "kum", "km", "late", "md", "mohd", "mohammad"})

# Canonical Indian name spelling aliases (lowercase)
_NAME_ALIASES: dict[str, str] = {
    "kr": "kumar",
    "kmr": "kumar",
    "kmar": "kumar",
    "prsd": "prasad",
    "prashad": "prasad",
    "pd": "prasad",
    "ydv": "yadav",
    "jadhav": "yadav",
    "sing": "singh",
    "sngh": "singh",
    "mhd": "mohammad",
    "mohd": "mohammad",
    "md": "mohammad",
    "devi": "devi",
    "dvi": "devi",
    "ram": "ram",
    "das": "das",
    "dass": "das",
    "lal": "lal",
    "lall": "lal",
    "nandelal": "nandlal",
    "nandlal": "nandlal",
    "brahamdev": "brahmadev",
    "brahmadeo": "brahmadev",
    "brahmdeo": "brahmadev",
    "brahamdeo": "brahmadev",
    "raviroshan": "raviraushan",
    "raviraushan": "raviraushan",
    "raushan": "roshan",
    "roshan": "roshan",
    "bhagavan": "bhagwan",
    "bhagwan": "bhagwan",
    "balesvar": "baleshwar",
    "baleshwar": "baleshwar",
    "baleswar": "baleshwar",
    "manjhee": "manjhi",
    "manjhi": "manjhi",
    "jamdar": "jamadar",
    "jamadar": "jamadar",
    "sitaram": "sitaram",
    "seetaram": "sitaram",
    "chinta": "chinta",
    "chintaa": "chinta",
}


def has_hindi(text: str) -> bool:
    return bool(_DEVANAGARI_RE.search(str(text or "")))


def has_english(text: str) -> bool:
    return bool(_LATIN_RE.search(str(text or "")))


def _transliterate_devanagari_word(word: str) -> str:
    """Convert a single Devanagari word to clean phonetic Roman text."""
    out: list[str] = []
    n = len(word)
    i = 0

    while i < n:
        ch = word[i]

        # Special conjuncts
        if ch == "क" and i + 2 < n and word[i + 1] == _HALANT and word[i + 2] == "ष":
            out.append("ksh")
            i += 3
            if i < n and word[i] in _MATRAS:
                out.append(_MATRAS[word[i]])
                i += 1
            elif i < n and word[i] == _HALANT:
                i += 1
            elif i < n and word[i] in _CONSONANTS:
                out.append("a")
            continue

        if ch == "ज" and i + 2 < n and word[i + 1] == _HALANT and word[i + 2] == "ञ":
            out.append("gy")
            i += 3
            if i < n and word[i] in _MATRAS:
                out.append(_MATRAS[word[i]])
                i += 1
            elif i < n and word[i] == _HALANT:
                i += 1
            else:
                out.append("a")
            continue

        if ch in _INDEP_VOWELS:
            out.append(_INDEP_VOWELS[ch])
            i += 1
            continue

        if ch in _CONSONANTS:
            rom = _CONSONANTS[ch]
            i += 1
            # Optional nukta
            if i < n and word[i] == _NUKTA:
                rom = _NUKTA_MAP.get(ch, rom)
                i += 1
            out.append(rom)

            if i < n and word[i] == _HALANT:
                i += 1
                continue
            if i < n and word[i] in _MATRAS:
                out.append(_MATRAS[word[i]])
                i += 1
                continue
            # Inherent vowel 'a' — drop at end of word for Hindi schwa deletion
            if i < n:
                nxt = word[i]
                if nxt in _NASALS:
                    out.append("a")
                elif nxt in _CONSONANTS or nxt in _INDEP_VOWELS:
                    out.append("a")
            continue

        if ch in _MATRAS:
            out.append(_MATRAS[ch])
            i += 1
            continue

        if ch in _NASALS:
            # Before labial consonants (p, ph, b, bh, m), anusvara often sounds like 'm', else 'n'
            if i + 1 < n and word[i + 1] in ("प", "फ", "ब", "भ", "म"):
                out.append("m")
            else:
                out.append("n")
            i += 1
            continue

        if ch == _VISARGA:
            out.append("h")
            i += 1
            continue

        if ch == _HALANT or ch == _NUKTA:
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def transliterate_to_roman(text: str) -> str:
    """Transliterate any Hindi (Devanagari) segments to lowercase Roman, leaving English intact."""
    s = str(text or "").strip()
    if not s:
        return ""
    if not has_hindi(s):
        return s.lower()

    tokens = re.split(r"(\s+)", s)
    out: list[str] = []
    for tok in tokens:
        if _DEVANAGARI_RE.search(tok):
            out.append(_transliterate_devanagari_word(tok))
        else:
            out.append(tok.lower())
    return "".join(out)


def normalize_name(text: str) -> str:
    """Produce a clean lowercase Roman string with aliases & punctuation normalized."""
    rom = transliterate_to_roman(text)
    rom = _STRIP_PUNCT_RE.sub(" ", rom)
    rom = _MULTI_SPACE_RE.sub(" ", rom).strip()
    if not rom:
        return ""
    tokens = []
    for t in rom.split(" "):
        if not t:
            continue
        if t in _HONORIFICS:
            continue
        tokens.append(_NAME_ALIASES.get(t, t))
    return " ".join(tokens)


def phonetic_skeleton(text: str) -> str:
    """Collapse Indian Roman/Hindi spelling variations into a comparable phonetic key."""
    s = normalize_name(text)
    if not s:
        return ""
    # Replace common phonetic equivalents
    replacements = (
        ("chh", "c"),
        ("ch", "c"),
        ("sh", "s"),
        ("zh", "z"),
        ("ph", "f"),
        ("bh", "b"),
        ("gh", "g"),
        ("kh", "k"),
        ("th", "t"),
        ("dh", "d"),
        ("jh", "j"),
        ("rh", "r"),
        ("qu", "k"),
        ("q", "k"),
        ("w", "v"),
        ("v", "b"),
        ("z", "j"),
        ("x", "ks"),
        ("ee", "i"),
        ("ea", "i"),
        ("oo", "u"),
        ("ou", "o"),
        ("au", "o"),
        ("ao", "o"),
        ("ai", "e"),
        ("ae", "e"),
        ("ey", "e"),
        ("aa", "a"),
        ("iy", "i"),
        ("yy", "y"),
        ("y", "i"),
    )
    out_tokens: list[str] = []
    for tok in s.split(" "):
        t = tok
        for old, new in replacements:
            t = t.replace(old, new)
        # Collapse consecutive duplicate chars (ll->l, ss->s, mm->m)
        t = re.sub(r"(.)\1+", r"\1", t)
        # Strip silent internal 'a' difference in long Indian names (nandlal vs nandelal, brahamdev vs brahmdev)
        if len(t) >= 5:
            t_skel = t[0] + re.sub(r"[aeiou]", "", t[1:])
            if len(t_skel) >= 3:
                t = t_skel
        out_tokens.append(t)
    return " ".join(out_tokens)


def _char_ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _consonant_skeleton(token: str) -> str:
    """Strict vowel-light skeleton for matching schwa-dropped Hindi transliterations."""
    if not token:
        return ""
    s = token
    for old, new in (
        ("chh", "c"), ("ch", "c"), ("sh", "s"), ("ph", "f"),
        ("bh", "b"), ("gh", "g"), ("kh", "k"), ("th", "t"),
        ("dh", "d"), ("jh", "j"), ("rh", "r"), ("w", "v"), ("v", "b"),
        ("q", "k"), ("z", "j"), ("ee", "i"), ("oo", "u"),
        ("ou", "o"), ("au", "o"), ("ai", "e"), ("aa", "a"),
    ):
        s = s.replace(old, new)
    s = re.sub(r"(.)\1+", r"\1", s)
    if len(s) <= 2:
        return s
    return s[0] + re.sub(r"[aeiou]", "", s[1:])


def _token_pair_score(t1: str, t2: str) -> float:
    """Best similarity between two individual name tokens (0.0 .. 1.0)."""
    if not t1 or not t2:
        return 0.0
    if t1 == t2:
        return 1.0
    r_direct = _char_ratio(t1, t2)
    s1 = phonetic_skeleton(t1)
    s2 = phonetic_skeleton(t2)
    if s1 and s2 and s1 == s2:
        return max(r_direct, 0.96)
    r_phon = _char_ratio(s1, s2)
    c1 = _consonant_skeleton(t1)
    c2 = _consonant_skeleton(t2)
    if c1 and c2 and len(c1) >= 3 and c1 == c2:
        # Strong cross-script match (e.g., नन्दलाल <-> NANDELAL, रविरौशन <-> RAVIROSHAN)
        return max(r_direct, r_phon, 0.94)
    r_cons = _char_ratio(c1, c2) if (c1 and c2) else 0.0
    return max(r_direct, r_phon * 0.97, r_cons * 0.92)


def compute_name_similarity(a: str, b: str) -> float:
    """Compute cross-script Hindi/English fuzzy name similarity (0.0 .. 100.0).

    Combines direct normalized match, phonetic skeleton match, and token-order-insensitive match.
    """
    na = normalize_name(a)
    nb = normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 100.0

    # Joined (handles "Raviranjan" vs "Ravi Ranjan" or "Raviraushan" vs "Ravi Raushan")
    ja = na.replace(" ", "")
    jb = nb.replace(" ", "")
    if ja == jb:
        return 99.0

    # Phonetic joined
    pa = phonetic_skeleton(na).replace(" ", "")
    pb = phonetic_skeleton(nb).replace(" ", "")
    if pa and pb and pa == pb:
        return 96.5

    # Consonant joined
    ca = _consonant_skeleton(ja)
    cb = _consonant_skeleton(jb)
    joined_cons = _char_ratio(ca, cb) * 95.0 if (len(ca) >= 4 and len(cb) >= 4) else 0.0
    if len(ca) >= 5 and ca == cb:
        joined_cons = max(joined_cons, 95.0)

    joined_direct = _char_ratio(ja, jb) * 100.0
    joined_phon = _char_ratio(pa, pb) * 97.0

    # Token-order-insensitive bidirectional match
    ta = na.split(" ")
    tb = nb.split(" ")
    if len(ta) == 1 and len(tb) == 1:
        tok_score = _token_pair_score(ta[0], tb[0]) * 100.0
    else:
        # Match every token from shorter against best unused token from longer
        def _directional(src: list[str], dst: list[str]) -> float:
            if not src or not dst:
                return 0.0
            used: set[int] = set()
            total = 0.0
            for s_tok in src:
                best = 0.0
                best_j = -1
                for j, d_tok in enumerate(dst):
                    if j in used:
                        continue
                    sc = _token_pair_score(s_tok, d_tok)
                    if sc > best:
                        best = sc
                        best_j = j
                if best_j >= 0:
                    used.add(best_j)
                total += best
            return (total / len(src)) * 100.0

        d_ab = _directional(ta, tb)
        d_ba = _directional(tb, ta)
        # Penalize extra missing tokens lightly so "AJAY KUMAR" doesn't get 100% against "AJAY"
        tok_score = (d_ab * 0.5) + (d_ba * 0.5)
        if len(ta) == len(tb) and d_ab >= 92.0 and d_ba >= 92.0:
            tok_score = max(tok_score, (d_ab + d_ba) * 0.5)

    # Full sentence ratio
    full_direct = _char_ratio(na, nb) * 100.0

    best_score = max(full_direct, joined_direct, joined_phon, joined_cons, tok_score)
    return round(min(100.0, max(0.0, best_score)), 2)


def parse_dropdown_option(
    raw_text: str,
    delimiter: str = "auto",
    id_index: int = 0,
    primary_index: int = 1,
    secondary_index: int = 2,
) -> dict[str, str]:
    """Parse structured dropdown items like:
    'BH-07-004-003-03967200/1058 - नन्दलाल प्रसाद - ब्रहमदेव यादव'
    into {raw, id, primary, secondary}.
    """
    text = re.sub(r"\s+", " ", str(raw_text or "")).strip()
    if not text:
        return {"raw": "", "id": "", "primary": "", "secondary": ""}

    if delimiter == "none":
        return {"raw": text, "id": "", "primary": text, "secondary": ""}

    sep: str | None = None
    if delimiter == "auto":
        for cand in (" - ", " – ", " — ", " | ", " / "):
            if cand in text:
                sep = cand
                break
        if sep is None and "|" in text:
            sep = "|"
    else:
        sep = delimiter

    if not sep:
        return {"raw": text, "id": "", "primary": text, "secondary": ""}

    parts = [p.strip() for p in text.split(sep) if p.strip()]
    if len(parts) == 1:
        return {"raw": text, "id": "", "primary": parts[0], "secondary": ""}

    def _get(idx: int) -> str:
        return parts[idx] if 0 <= idx < len(parts) else ""

    if delimiter == "auto" and len(parts) == 2:
        # Either "ID - Name" or "Name - Father"
        first_looks_like_id = bool(re.search(r"\d", parts[0]))
        if first_looks_like_id:
            return {"raw": text, "id": parts[0], "primary": parts[1], "secondary": ""}
        return {"raw": text, "id": "", "primary": parts[0], "secondary": parts[1]}

    return {
        "raw": text,
        "id": _get(id_index),
        "primary": _get(primary_index),
        "secondary": _get(secondary_index),
    }


def match_best_option(
    primary_query: str,
    secondary_query: str,
    options: list[dict[str, Any]],
    threshold: float = 90.0,
    min_gap: float = 3.0,
    primary_weight: float = 60.0,
    secondary_weight: float = 40.0,
    delimiter: str = "auto",
    id_index: int = 0,
    primary_index: int = 1,
    secondary_index: int = 2,
    use_secondary: bool = True,
) -> dict[str, Any]:
    """Find best matching option with Hindi<->English phonetic fuzzy matching & tie guard."""
    pq = str(primary_query or "").strip()
    sq = str(secondary_query or "").strip() if use_secondary else ""

    if not options:
        return {
            "status": "NO_OPTIONS",
            "matched": False,
            "ambiguous": False,
            "score": 0.0,
            "primary_score": 0.0,
            "secondary_score": 0.0,
            "second_score": 0.0,
            "gap": 0.0,
            "option": None,
            "parsed": None,
            "reason": "Dropdown had no selectable options.",
        }

    if not pq and not sq:
        return {
            "status": "NO_QUERY",
            "matched": False,
            "ambiguous": False,
            "score": 0.0,
            "primary_score": 0.0,
            "secondary_score": 0.0,
            "second_score": 0.0,
            "gap": 0.0,
            "option": None,
            "parsed": None,
            "reason": "Row has empty match name(s).",
        }

    pw = max(0.0, float(primary_weight))
    sw = max(0.0, float(secondary_weight)) if (use_secondary and sq) else 0.0
    if pw + sw <= 0:
        pw, sw = 100.0, 0.0

    scored: list[tuple[float, float, float, dict[str, Any], dict[str, str]]] = []
    for opt in options:
        raw_text = str(opt.get("text", "") or "").strip()
        if not raw_text:
            continue
        parsed = opt.get("parsed")
        if not isinstance(parsed, dict):
            parsed = parse_dropdown_option(raw_text, delimiter, id_index, primary_index, secondary_index)

        cand_p = parsed.get("primary") or raw_text
        cand_s = parsed.get("secondary") or ""

        p_sc = compute_name_similarity(pq, cand_p) if pq else 0.0
        if sw > 0 and cand_s:
            s_sc = compute_name_similarity(sq, cand_s)
            combo = (p_sc * pw + s_sc * sw) / (pw + sw)
        elif sw > 0 and not cand_s:
            # Candidate has no secondary part — fall back to full text comparison
            s_sc = compute_name_similarity(sq, raw_text)
            combo = p_sc * 0.85 + s_sc * 0.15
        else:
            s_sc = 0.0
            combo = p_sc

        # Also check flipped order (in rare portals where Father appears before Name)
        if sw > 0 and cand_s and pq and sq:
            rev_p = compute_name_similarity(pq, cand_s)
            rev_s = compute_name_similarity(sq, cand_p)
            rev_combo = ((rev_p * pw + rev_s * sw) / (pw + sw)) - 4.0  # slight penalty for reversed slot
            if rev_combo > combo:
                combo, p_sc, s_sc = rev_combo, rev_p, rev_s

        scored.append((round(combo, 2), round(p_sc, 2), round(s_sc, 2), opt, parsed))

    if not scored:
        return {
            "status": "NO_OPTIONS",
            "matched": False,
            "ambiguous": False,
            "score": 0.0,
            "primary_score": 0.0,
            "secondary_score": 0.0,
            "second_score": 0.0,
            "gap": 0.0,
            "option": None,
            "parsed": None,
            "reason": "Dropdown had no non-empty options.",
        }

    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    best_sc, best_p, best_s, best_opt, best_parsed = scored[0]
    second_sc = scored[1][0] if len(scored) > 1 else 0.0
    gap = round(best_sc - second_sc, 2)

    thr = float(threshold)
    mg = max(0.0, float(min_gap))

    if best_sc < thr:
        return {
            "status": "LOW_SCORE",
            "matched": False,
            "ambiguous": False,
            "score": best_sc,
            "primary_score": best_p,
            "secondary_score": best_s,
            "second_score": second_sc,
            "gap": gap,
            "option": best_opt,
            "parsed": best_parsed,
            "reason": f"Best match {best_sc:.1f}% < threshold {thr:.0f}% (Primary {best_p:.1f}%, Secondary {best_s:.1f}%).",
        }

    if len(scored) > 1 and second_sc >= thr and gap < mg:
        return {
            "status": "AMBIGUOUS",
            "matched": False,
            "ambiguous": True,
            "score": best_sc,
            "primary_score": best_p,
            "secondary_score": best_s,
            "second_score": second_sc,
            "gap": gap,
            "option": best_opt,
            "parsed": best_parsed,
            "reason": (
                f"Ambiguous tie: top match {best_sc:.1f}% vs #2 {second_sc:.1f}% "
                f"(gap {gap:.1f}% < min {mg:.1f}%). Skipped for safety."
            ),
        }

    return {
        "status": "MATCHED",
        "matched": True,
        "ambiguous": False,
        "score": best_sc,
        "primary_score": best_p,
        "secondary_score": best_s,
        "second_score": second_sc,
        "gap": gap,
        "option": best_opt,
        "parsed": best_parsed,
        "reason": f"Matched {best_sc:.1f}% (Primary {best_p:.1f}%, Secondary {best_s:.1f}%, gap {gap:.1f}%).",
    }


def _to_number(val: Any) -> float | None:
    s = str(val or "").strip().replace(",", "").replace("₹", "").replace("%", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        m = re.search(r"-?\d+(?:\.\d+)?", s)
        return float(m.group(0)) if m else None


def evaluate_single_condition(cond: dict[str, Any], ctx: dict[str, Any]) -> tuple[bool, str]:
    """Evaluate ONE safe conditional rule against a row context dict (zero eval/exec)."""
    field = str(cond.get("field", "") or "").strip()
    op = str(cond.get("operator", "contains") or "contains").strip().lower()
    expected = str(cond.get("value", "") or "")
    case_sensitive = bool(cond.get("case_sensitive", False))

    actual_raw = ctx.get(field, "")
    actual_str = str("" if actual_raw is None else actual_raw).strip()

    lhs = actual_str if case_sensitive else actual_str.lower()
    rhs = expected.strip() if case_sensitive else expected.strip().lower()

    if op == "equals":
        ok = lhs == rhs
    elif op == "not_equals":
        ok = lhs != rhs
    elif op == "contains":
        ok = rhs in lhs
    elif op == "not_contains":
        ok = rhs not in lhs
    elif op == "starts_with":
        ok = lhs.startswith(rhs)
    elif op == "ends_with":
        ok = lhs.endswith(rhs)
    elif op == "regex":
        try:
            flags = 0 if case_sensitive else re.IGNORECASE
            ok = bool(re.search(expected, actual_str, flags))
        except re.error as exc:
            return False, f"Invalid regex '{expected}': {exc}"
    elif op == "is_empty":
        ok = actual_str == ""
    elif op == "is_not_empty":
        ok = actual_str != ""
    elif op == "is_hindi":
        ok = has_hindi(actual_str)
    elif op == "is_english":
        ok = has_english(actual_str) and not has_hindi(actual_str)
    elif op == "is_checked":
        ok = bool(ctx.get("_checkbox_checked", False))
    elif op == "is_unchecked":
        ok = not bool(ctx.get("_checkbox_checked", False))
    elif op == "is_matched":
        ok = bool(ctx.get("_matched", False))
    elif op == "is_ambiguous":
        ok = bool(ctx.get("_ambiguous", False))
    elif op in ("gt", "gte", "lt", "lte", "eq_num", "neq_num", "score_gte", "score_lt"):
        num_lhs = _to_number(ctx.get("_score", actual_raw) if op.startswith("score_") else actual_raw)
        num_rhs = _to_number(expected)
        if num_lhs is None or num_rhs is None:
            ok = False
        elif op in ("gt",):
            ok = num_lhs > num_rhs
        elif op in ("gte", "score_gte"):
            ok = num_lhs >= num_rhs
        elif op in ("lt", "score_lt"):
            ok = num_lhs < num_rhs
        elif op == "lte":
            ok = num_lhs <= num_rhs
        elif op == "eq_num":
            ok = num_lhs == num_rhs
        else:
            ok = num_lhs != num_rhs
    else:
        return False, f"Unknown operator '{op}'"

    label = f"{field} {op} {expected!r}".strip()
    return ok, (f"TRUE ({label})" if ok else f"FALSE ({label}, got {actual_str!r})")


def evaluate_condition_group(
    conditions: list[dict[str, Any]],
    logic: str,
    ctx: dict[str, Any],
) -> tuple[bool, str]:
    """Evaluate a list of conditions combined with AND or OR. Empty list => True."""
    active = [c for c in (conditions or []) if isinstance(c, dict) and c.get("enabled", True)]
    if not active:
        return True, "No condition filter"

    results = [evaluate_single_condition(c, ctx) for c in active]
    mode = str(logic or "AND").strip().upper()
    if mode == "OR":
        passed = any(ok for ok, _ in results)
        reasons = [r for ok, r in results if ok] or [r for _, r in results]
        return passed, " OR ".join(reasons[:2])

    passed = all(ok for ok, _ in results)
    reasons = [r for ok, r in results if not ok] or [r for _, r in results]
    return passed, " AND ".join(reasons[:2])
