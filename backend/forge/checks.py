"""Best-effort parser for common CHECK constraint shapes.

Understood: col <op> literal, col <op> col, char_length(col) <op> n, col = ANY(ARRAY[..]),
col IN (..), col <> '', and `col IS NULL OR <expr>`. Anything else is reported as unparsed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional

NOW = "__NOW__"

_CAST = re.compile(
    r"::\s*(?:character varying|character|varchar|bpchar|text|integer|int4|bigint|int8|smallint|int2|"
    r"numeric|double precision|real|boolean|date|timestamp(?: without time zone| with time zone)?|"
    r"timestamptz|time(?: without time zone| with time zone)?|uuid|jsonb?|[a-z_][a-z0-9_]*)"
    r"(?:\(\d+(?:,\s*\d+)?\))?(?:\[\])?", re.I)
_NUM = r"-?\d+(?:\.\d+)?"
_OPS = r"(>=|<=|<>|!=|>|<|=)"


@dataclass
class ColumnConstraint:
    lo: Any = None
    lo_strict: bool = False
    hi: Any = None
    hi_strict: bool = False
    allowed: Optional[list[str]] = None
    min_len: Optional[int] = None
    max_len: Optional[int] = None
    not_equal: list[Any] = field(default_factory=list)


@dataclass
class Comparison:           # left <op> right, both columns of the same table
    left: str
    op: str
    right: str


@dataclass
class ParsedChecks:
    columns: dict[str, ColumnConstraint] = field(default_factory=dict)
    comparisons: list[Comparison] = field(default_factory=list)
    unparsed: list[str] = field(default_factory=list)

    def col(self, name: str) -> ColumnConstraint:
        return self.columns.setdefault(name, ColumnConstraint())


def _strip_outer(s: str) -> str:
    s = s.strip()
    while s.startswith("(") and s.endswith(")"):
        depth = 0
        for i, ch in enumerate(s):
            depth += ch == "("
            depth -= ch == ")"
            if depth == 0 and i < len(s) - 1:
                return s
        s = s[1:-1].strip()
    return s


def _split_top(s: str, word: str) -> list[str]:
    parts, depth, cur, i, inq = [], 0, "", 0, False
    token = f" {word} "
    while i < len(s):
        ch = s[i]
        if ch == "'":
            inq = not inq
        if not inq:
            depth += ch == "("
            depth -= ch == ")"
            if depth == 0 and s[i:i + len(token)].upper() == token:
                parts.append(cur); cur = ""; i += len(token); continue
        cur += ch; i += 1
    parts.append(cur)
    return parts


def _literal(tok: str) -> tuple[bool, Any]:
    tok = tok.strip()
    if re.fullmatch(_NUM, tok):
        return True, Decimal(tok)
    if len(tok) >= 2 and tok[0] == tok[-1] == "'":
        return True, tok[1:-1].replace("''", "'")
    if tok.upper() in ("CURRENT_DATE", "NOW()", "CURRENT_TIMESTAMP", "LOCALTIMESTAMP"):
        return True, NOW
    return False, None


def _quoted_list(body: str) -> list[str]:
    return [m.replace("''", "'") for m in re.findall(r"'((?:[^']|'')*)'", body)]


def _apply_cmp(cc: ColumnConstraint, op: str, v: Any) -> None:
    if op in (">", ">="):
        if cc.lo is None or (isinstance(v, type(cc.lo)) and v > cc.lo):
            cc.lo, cc.lo_strict = v, op == ">"
    elif op in ("<", "<="):
        if cc.hi is None or (isinstance(v, type(cc.hi)) and v < cc.hi):
            cc.hi, cc.hi_strict = v, op == "<"
    elif op == "=":
        cc.lo = cc.hi = v
        cc.lo_strict = cc.hi_strict = False
    else:
        cc.not_equal.append(v)


_FLIP = {">": "<", ">=": "<=", "<": ">", "<=": ">=", "=": "=", "<>": "<>", "!=": "<>"}


def _parse_part(p: str, out: ParsedChecks) -> bool:
    p = _strip_outer(p)
    ors = _split_top(p, "OR")
    if len(ors) == 2:
        a, b = _strip_outer(ors[0]), _strip_outer(ors[1])
        if re.fullmatch(r"\w+ IS NULL", a, re.I):
            return _parse_part(b, out)
        if re.fullmatch(r"\w+ IS NULL", b, re.I):
            return _parse_part(a, out)
        return False
    if re.fullmatch(r"\w+ IS NOT NULL", p, re.I):
        return True
    m = re.fullmatch(r"(?:char_length|length)\((\w+)\) " + _OPS + r" (\d+)", p, re.I)
    if m:
        col, op, n = m.group(1), m.group(2), int(m.group(3))
        cc = out.col(col)
        if op in (">=", ">"):
            cc.min_len = max(cc.min_len or 0, n + (op == ">"))
        elif op in ("<=", "<"):
            v = n - (op == "<")
            cc.max_len = v if cc.max_len is None else min(cc.max_len, v)
        elif op == "=":
            cc.min_len = cc.max_len = n
        return True
    m = re.fullmatch(r"(\w+) = ANY \(*ARRAY\[(.*)\]\)*", p, re.I | re.S) or \
        re.fullmatch(r"(\w+) IN \((.*)\)", p, re.I | re.S)
    if m:
        vals = _quoted_list(m.group(2))
        if not vals:
            vals = re.findall(_NUM, m.group(2))
        if vals:
            cc = out.col(m.group(1))
            cc.allowed = vals if cc.allowed is None else [v for v in cc.allowed if v in vals]
            return True
        return False
    m = re.fullmatch(r"(\w+) " + _OPS + r" (.+)", p, re.S)
    if m:
        left, op, rhs = m.group(1), m.group(2), m.group(3).strip()
        ok, val = _literal(rhs)
        if ok:
            if op in ("<>", "!=") and val == "":
                cc = out.col(left); cc.min_len = max(cc.min_len or 0, 1)
            else:
                _apply_cmp(out.col(left), "<>" if op == "!=" else op, val)
            return True
        if re.fullmatch(r"\w+", rhs):
            out.comparisons.append(Comparison(left, "<>" if op == "!=" else op, rhs))
            return True
    m = re.fullmatch(_NUM + " " + _OPS + r" (\w+)", p)
    if m:
        ok, val = _literal(p.split()[0])
        _apply_cmp(out.col(m.group(2)), _FLIP[m.group(1)], val)
        return True
    return False


def parse_checks(exprs: list[str]) -> ParsedChecks:
    out = ParsedChecks()
    for raw in exprs:
        s = re.sub(r"^\s*CHECK\s*", "", raw.strip(), flags=re.I)
        s = re.sub(r"\s+(NOT VALID|NO INHERIT)\s*$", "", s, flags=re.I)
        s = _CAST.sub("", s)
        s = re.sub(r"(?<![\w])\((" + _NUM + r"|\w+)\)", r"\1", s)
        s = " ".join(s.split())
        ok_all = True
        for part in _split_top(_strip_outer(s), "AND"):
            if not _parse_part(part, out):
                ok_all = False
        if not ok_all:
            out.unparsed.append(raw)
    return out
