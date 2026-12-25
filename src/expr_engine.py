"""Safe All-in-One Formula / Expression Engine (Python ast whitelist — ZERO eval/exec!).

Supports BOTH JavaScript-style (`&&`, `||`, `!`, `===`, `!==`, `true`, `false`, `null`)
AND Python-style (`and`, `or`, `not`, `==`, `!=`, `True`, `False`, `None`, `in`) syntax,
plus 20+ built-in string, math, regex, Hindi<->English phonetic, and conditional helpers.

100% antivirus-safe: blocks all imports, file I/O, dunder access, and arbitrary attributes.
"""

from __future__ import annotations

import ast
import operator
import re
from typing import Any

from matcher import compute_name_similarity, has_english, has_hindi, normalize_name, transliterate_to_roman

_MAX_EXPR_LEN = 2000
_MAX_NODES = 250


def _to_num(val: Any, default: float = 0.0) -> float:
    if isinstance(val, bool):
        return 1.0 if val else 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val or "").strip().replace(",", "").replace("₹", "").replace("%", "")
    if not s:
        return default
    try:
        return float(s)
    except ValueError:
        m = re.search(r"-?\d+(?:\.\d+)?", s)
        return float(m.group(0)) if m else default


def _to_str(val: Any) -> str:
    return "" if val is None else str(val)


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    s = str(val or "").strip().lower()
    if s in ("", "0", "false", "no", "null", "none"):
        return False
    return True


def _fn_regex(text: Any, pattern: Any, ignore_case: bool = True) -> bool:
    try:
        flags = re.IGNORECASE if ignore_case else 0
        return bool(re.search(_to_str(pattern), _to_str(text), flags))
    except re.error:
        return False


def _fn_split_get(text: Any, sep: Any, idx: Any, default: str = "") -> str:
    parts = _to_str(text).split(_to_str(sep))
    i = int(_to_num(idx, 0))
    return parts[i].strip() if -len(parts) <= i < len(parts) else _to_str(default)


def _fn_in_list(val: Any, *items: Any) -> bool:
    v = _to_str(val).strip().lower()
    return any(v == _to_str(it).strip().lower() for it in items)


def _fn_contains_any(text: Any, *needles: Any) -> bool:
    t = _to_str(text).lower()
    return any(_to_str(n).lower() in t for n in needles if _to_str(n) != "")


# Strictly whitelisted helper functions available inside formulas
_SAFE_FUNCS: dict[str, Any] = {
    # String helpers
    "lower": lambda x: _to_str(x).lower(),
    "upper": lambda x: _to_str(x).upper(),
    "trim": lambda x: _to_str(x).strip(),
    "len": lambda x: len(x) if isinstance(x, (list, tuple, dict, str)) else len(_to_str(x)),
    "str": _to_str,
    "contains": lambda text, sub: _to_str(sub).lower() in _to_str(text).lower(),
    "contains_any": _fn_contains_any,
    "starts_with": lambda text, pre: _to_str(text).lower().startswith(_to_str(pre).lower()),
    "ends_with": lambda text, suf: _to_str(text).lower().endswith(_to_str(suf).lower()),
    "replace": lambda text, old, new="": _to_str(text).replace(_to_str(old), _to_str(new)),
    "split_get": _fn_split_get,
    "matches": _fn_regex,
    "regex": _fn_regex,
    "is_empty": lambda x: _to_str(x).strip() == "",
    "not_empty": lambda x: _to_str(x).strip() != "",
    "in_list": _fn_in_list,
    # Math / Numeric helpers
    "num": _to_num,
    "int": lambda x: int(_to_num(x, 0)),
    "abs": lambda x: abs(_to_num(x, 0)),
    "round": lambda x, d=0: round(_to_num(x, 0), int(_to_num(d, 0))),
    "min": lambda *args: min((_to_num(a) for a in args), default=0.0),
    "max": lambda *args: max((_to_num(a) for a in args), default=0.0),
    # Hindi <-> English & Fuzzy Name helpers (Offline!)
    "is_hindi": lambda x: has_hindi(_to_str(x)),
    "is_english": lambda x: has_english(_to_str(x)) and not has_hindi(_to_str(x)),
    "roman": lambda x: transliterate_to_roman(_to_str(x)),
    "norm": lambda x: normalize_name(_to_str(x)),
    "sim": lambda a, b: compute_name_similarity(_to_str(a), _to_str(b)),
    # Conditional helper
    "if_else": lambda cond, a, b: a if _to_bool(cond) else b,
    "bool": _to_bool,
}

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: lambda a, b: a / b if b != 0 else 0.0,
    ast.FloorDiv: lambda a, b: a // b if b != 0 else 0.0,
    ast.Mod: lambda a, b: a % b if b != 0 else 0.0,
    ast.Pow: lambda a, b: a ** b if abs(b) <= 10 else 0.0,
}


def _js_to_python_expr(expr: str) -> str:
    """Safely convert JS logical/literal tokens outside string literals into Python syntax."""
    s = str(expr or "").strip()
    if not s:
        return ""

    out: list[str] = []
    n = len(s)
    i = 0
    in_quote: str | None = None

    while i < n:
        ch = s[i]
        # Preserve single/double quoted strings verbatim
        if in_quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(s[i + 1])
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue

        if ch in ("'", '"'):
            in_quote = ch
            out.append(ch)
            i += 1
            continue

        # JS operators outside strings
        if s.startswith("===", i):
            out.append("==")
            i += 3
            continue
        if s.startswith("!==", i):
            out.append("!=")
            i += 3
            continue
        if s.startswith("&&", i):
            out.append(" and ")
            i += 2
            continue
        if s.startswith("||", i):
            out.append(" or ")
            i += 2
            continue
        if ch == "!" and not s.startswith("!=", i):
            out.append(" not ")
            i += 1
            continue

        # JS boolean/null word tokens
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (s[j].isalnum() or s[j] == "_"):
                j += 1
            word = s[i:j]
            if word == "true":
                out.append("True")
            elif word == "false":
                out.append("False")
            elif word == "null":
                out.append("None")
            else:
                out.append(word)
            i = j
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _lookup_var(name: str, env: dict[str, Any]) -> Any:
    """Case-insensitive lookup with normalized slug support (e.g. `head_name` -> `Head Name`)."""
    if name in env:
        return env[name]
    low = name.lower()
    if low in env:
        return env[low]
    slug = re.sub(r"[^a-z0-9]+", "_", low).strip("_")
    for k, v in env.items():
        ks = re.sub(r"[^a-z0-9]+", "_", str(k).lower()).strip("_")
        if ks == slug:
            return v
    return ""


def _eval_node(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, env)

    if isinstance(node, ast.Constant):
        return node.value

    if isinstance(node, ast.Name):
        return _lookup_var(node.id, env)

    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval_node(el, env) for el in node.elts]

    if isinstance(node, ast.UnaryOp):
        val = _eval_node(node.operand, env)
        if isinstance(node.op, ast.Not):
            return not _to_bool(val)
        if isinstance(node.op, ast.USub):
            return -_to_num(val)
        if isinstance(node.op, ast.UAdd):
            return +_to_num(val)
        raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")

    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            result: Any = True
            for v in node.values:
                result = _eval_node(v, env)
                if not _to_bool(result):
                    return result
            return result
        if isinstance(node.op, ast.Or):
            result = False
            for v in node.values:
                result = _eval_node(v, env)
                if _to_bool(result):
                    return result
            return result
        raise ValueError(f"Unsupported boolean operator: {type(node.op).__name__}")

    if isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _BIN_OPS:
            raise ValueError(f"Unsupported binary operator: {op_type.__name__}")
        left = _eval_node(node.left, env)
        right = _eval_node(node.right, env)
        if op_type is ast.Add and (isinstance(left, str) or isinstance(right, str)):
            return _to_str(left) + _to_str(right)
        return _BIN_OPS[op_type](_to_num(left), _to_num(right))

    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, env)
        for op, comp in zip(node.ops, node.comparators):
            right = _eval_node(comp, env)
            ok = _compare(op, left, right)
            if not ok:
                return False
            left = right
        return True

    if isinstance(node, ast.IfExp):
        return _eval_node(node.body, env) if _to_bool(_eval_node(node.test, env)) else _eval_node(node.orelse, env)

    if isinstance(node, ast.Subscript):
        target = _eval_node(node.value, env)
        idx = _eval_node(node.slice, env)
        if isinstance(target, dict):
            return target.get(idx, "")
        if isinstance(target, (list, tuple, str)):
            i = int(_to_num(idx, 0))
            return target[i] if -len(target) <= i < len(target) else ""
        return ""

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise ValueError("Only built-in safe functions are allowed (no method/attribute calls).")
        fn_name = node.func.id
        if fn_name not in _SAFE_FUNCS:
            raise ValueError(f"Unknown or disallowed function '{fn_name}()'.")
        if node.keywords:
            raise ValueError("Keyword arguments are not supported in formulas.")
        args = [_eval_node(a, env) for a in node.args]
        return _SAFE_FUNCS[fn_name](*args)

    # Explicitly forbid Attribute (e.g. x.__class__), Import, Lambda, NamedExpr, etc.
    raise ValueError(f"Disallowed expression syntax: {type(node).__name__}")


def _compare(op: ast.cmpop, left: Any, right: Any) -> bool:
    if isinstance(op, ast.Eq):
        if isinstance(left, str) and isinstance(right, str):
            return left.strip().lower() == right.strip().lower()
        return left == right
    if isinstance(op, ast.NotEq):
        if isinstance(left, str) and isinstance(right, str):
            return left.strip().lower() != right.strip().lower()
        return left != right
    if isinstance(op, ast.In):
        if isinstance(right, (list, tuple, set)):
            return any(_compare(ast.Eq(), left, x) for x in right)
        return _to_str(left).lower() in _to_str(right).lower()
    if isinstance(op, ast.NotIn):
        return not _compare(ast.In(), left, right)

    ln = _to_num(left, float("nan"))
    rn = _to_num(right, float("nan"))
    if ln != ln or rn != rn:  # NaN check -> fall back to string comparison
        ls, rs = _to_str(left).lower(), _to_str(right).lower()
        if isinstance(op, ast.Lt):
            return ls < rs
        if isinstance(op, ast.LtE):
            return ls <= rs
        if isinstance(op, ast.Gt):
            return ls > rs
        if isinstance(op, ast.GtE):
            return ls >= rs
        return False

    if isinstance(op, ast.Lt):
        return ln < rn
    if isinstance(op, ast.LtE):
        return ln <= rn
    if isinstance(op, ast.Gt):
        return ln > rn
    if isinstance(op, ast.GtE):
        return ln >= rn
    return False


def evaluate_expression(expr: str, env: dict[str, Any]) -> tuple[bool, Any, str]:
    """Safely evaluate a formula (JS or Python syntax) against env.

    Returns (ok, value, error_message).
    """
    raw = str(expr or "").strip()
    if not raw:
        return True, True, ""
    if len(raw) > _MAX_EXPR_LEN:
        return False, False, f"Formula too long (max {_MAX_EXPR_LEN} chars)."

    py_expr = _js_to_python_expr(raw)
    try:
        tree = ast.parse(py_expr, mode="eval")
    except SyntaxError as exc:
        return False, False, f"Formula syntax error: {exc.msg}"

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > _MAX_NODES:
        return False, False, f"Formula too complex ({node_count} nodes, max {_MAX_NODES})."

    try:
        val = _eval_node(tree, env)
        return True, val, ""
    except Exception as exc:
        return False, False, str(exc)


def expr_is_truthy(val: Any) -> bool:
    return _to_bool(val)
