"""Column-aware value generators.

A generator is `fn(rng, i, row) -> value`. `build_generator` picks one from, in order:
an explicit per-column rule, an enum/CHECK allowed-list, a name heuristic, then the column type.
Every result is fitted to NOT NULL / length / numeric precision / CHECK bounds.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from random import Random
from typing import Any, Callable, Optional

from .checks import ColumnConstraint, NOW
from .types import TypeInfo

Gen = Callable[[Random, int, dict], Any]

FIRST = ["Ava", "Liam", "Noah", "Emma", "Olivia", "Mia", "Lucas", "Ethan", "Sofia", "Amir", "Priya", "Chen",
         "Yuki", "Mateo", "Zara", "Omar", "Elena", "Kofi", "Ines", "Rahul", "Hana", "Diego", "Nora", "Ivan"]
LAST = ["Smith", "Garcia", "Kim", "Patel", "Nguyen", "Muller", "Rossi", "Silva", "Khan", "Novak", "Okafor",
        "Tanaka", "Haddad", "Larsen", "Costa", "Ibrahim", "Reyes", "Berg", "Dubois", "Singh"]
CITIES = ["Springfield", "Riverton", "Lakeside", "Fairview", "Georgetown", "Ashford", "Brookfield", "Clinton",
          "Dayton", "Eastport", "Franklin", "Greenville", "Hudson", "Kingston"]
STATES = ["CA", "NY", "TX", "WA", "OR", "IL", "FL", "MA", "CO", "GA"]
COUNTRIES = ["United States", "Canada", "Germany", "France", "India", "Japan", "Brazil", "Australia", "Spain", "Kenya"]
COMPANY_A = ["Acme", "Globex", "Initech", "Umbra", "Vertex", "Nimbus", "Orbital", "Quanta", "Sable", "Tessera"]
COMPANY_B = ["Labs", "Systems", "Industries", "Partners", "Holdings", "Works", "Group", "Dynamics"]
STREETS = ["Main St", "Oak Ave", "Maple Dr", "Cedar Ln", "Pine Rd", "Elm St", "Lake View", "Sunset Blvd"]
PRODUCT_A = ["Compact", "Premium", "Eco", "Smart", "Classic", "Portable", "Deluxe", "Rugged"]
PRODUCT_B = ["Lamp", "Chair", "Bottle", "Backpack", "Speaker", "Notebook", "Kettle", "Monitor", "Desk", "Headset"]
WORDS = ("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore "
         "et dolore magna aliqua enim minim veniam quis nostrud exercitation ullamco laboris nisi aliquip").split()
DOMAINS = ["example.com", "example.org", "example.net"]       # reserved (RFC 2606): never real mailboxes
DOC_NETS = ["192.0.2", "198.51.100", "203.0.113"]             # reserved documentation ranges (RFC 5737)


@dataclass
class Ctx:
    table: str
    ref_date: dt.date


# ---------------------------------------------------------------- primitives

def _sentence(r: Random, lo=5, hi=12) -> str:
    w = [r.choice(WORDS) for _ in range(r.randint(lo, hi))]
    return w[0].capitalize() + " " + " ".join(w[1:]) + "."


def _first(r, i, p): return r.choice(FIRST)
def _last(r, i, p): return r.choice(LAST)
def _full(r, i, p): return f"{r.choice(FIRST)} {r.choice(LAST)}"
def _email(r, i, p): return f"{r.choice(FIRST).lower()}.{r.choice(LAST).lower()}{i}@{r.choice(DOMAINS)}"
def _username(r, i, p): return f"{r.choice(FIRST).lower()}{r.choice(LAST).lower()[:3]}{i}"
def _phone(r, i, p): return f"+1-{r.randint(201, 989)}-555-01{r.randint(0, 99):02d}"   # 555-01xx is fictional
def _ssn(r, i, p): return f"9{r.randint(0, 99):02d}-{r.randint(1, 99):02d}-{r.randint(1, 9999):04d}"  # 9xx never issued
def _city(r, i, p): return r.choice(CITIES)
def _state(r, i, p): return r.choice(STATES)
def _country(r, i, p): return r.choice(COUNTRIES)
def _zip(r, i, p): return f"{r.randint(10000, 99999)}"
def _address(r, i, p): return f"{r.randint(1, 9999)} {r.choice(STREETS)}"
def _company(r, i, p): return f"{r.choice(COMPANY_A)} {r.choice(COMPANY_B)}"
def _product(r, i, p): return f"{r.choice(PRODUCT_A)} {r.choice(PRODUCT_B)}"
def _word(r, i, p): return r.choice(WORDS)
def _title(r, i, p): return " ".join(w.capitalize() for w in (r.choice(WORDS) for _ in range(r.randint(2, 5))))
def _sentence_g(r, i, p): return _sentence(r)
def _paragraph(r, i, p): return " ".join(_sentence(r) for _ in range(r.randint(2, 4)))
def _url(r, i, p): return f"https://{r.choice(DOMAINS)}/{r.choice(WORDS)}/{r.randint(1, 9999)}"
def _ip(r, i, p): return f"{r.choice(DOC_NETS)}.{r.randint(1, 254)}"
def _uuid(r, i, p): return str(__import__("uuid").UUID(int=r.getrandbits(128), version=4))
def _hex(r, i, p): return "".join(r.choice("0123456789abcdef") for _ in range(32))
def _bool(r, i, p): return r.random() < 0.5
def _slug(r, i, p): return f"{r.choice(WORDS)}-{r.choice(WORDS)}-{i}"
def _color(r, i, p): return "#%06x" % r.getrandbits(24)
def _lat(r, i, p): return round(r.uniform(-85, 85), 5)
def _lng(r, i, p): return round(r.uniform(-180, 180), 5)

TEXT_GENS: dict[str, Gen] = {
    "first_name": _first, "last_name": _last, "full_name": _full, "email": _email, "username": _username,
    "phone": _phone, "ssn": _ssn, "city": _city, "state": _state, "country": _country, "zip": _zip,
    "address": _address, "company": _company, "product": _product, "word": _word, "title": _title,
    "sentence": _sentence_g, "paragraph": _paragraph, "url": _url, "ip": _ip, "uuid": _uuid, "hex": _hex,
    "slug": _slug, "color": _color,
}
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

# column-name heuristics -> text generator (checked in order)
NAME_RULES: list[tuple[re.Pattern, str]] = [(re.compile(p, re.I), g) for p, g in [
    (r"e_?mail", "email"), (r"phone|mobile|fax|msisdn", "phone"), (r"ssn|social_?sec", "ssn"),
    (r"first_?name|given_?name|fname", "first_name"), (r"last_?name|surname|family_?name|lname", "last_name"),
    (r"user_?name|login|handle|nick", "username"), (r"^ip(_?addr(ess)?)?$|_ip$", "ip"),
    (r"password|passwd|hash|token|secret|api_?key|salt", "hex"), (r"url|website|link|homepage", "url"),
    (r"slug", "slug"), (r"sku|code|serial|ref(erence)?(_?no|_?num)?$|number$", "code"), (r"colou?r", "color"),
    (r"company|organi[sz]ation|employer|vendor|supplier|merchant", "company"),
    (r"city|town", "city"), (r"^state$|province|region", "state"), (r"country", "country"),
    (r"zip|postal", "zip"), (r"address|street", "address"),
    (r"description|bio|notes?|comment|body|content|summary|message|details", "paragraph"),
    (r"title|subject|headline", "title"), (r"product|item_?name|sku_?name", "product"),
]]
NUM_RULES: list[tuple[re.Pattern, tuple]] = [(re.compile(p, re.I), v) for p, v in [
    (r"^age$", (18, 90)), (r"year", (1990, 2025)), (r"percent|pct|rate$|ratio", (0, 100)),
    (r"quantity|qty|count|units|stock", (1, 50)), (r"rating|score|stars", (1, 5)),
    (r"price|amount|total|cost|balance|salary|fee|revenue", (5, 2000)), (r"lat(itude)?$", (-85, 85)),
    (r"l(ng|on|ongitude)$", (-180, 180)),
]]
DATE_RULES = [(re.compile(p, re.I), v) for p, v in [
    (r"birth|dob", ("birth",)), (r"created|inserted|registered|signup|joined|opened", ("past", 730)),
    (r"updated|modified|changed", ("past", 90)), (r"deleted|closed|ended|expires|due|end", ("future", 365)),
]]


def infer_name(table: str, col: str, ti: TypeInfo) -> Optional[str]:
    if ti.kind != "text":
        return None
    c = col.lower()
    if c in ("name", "full_name", "fullname", "display_name"):
        t = table.lower()
        if re.search(r"compan|org|vendor|supplier|merchant|customer_acc", t):
            return "company"
        if re.search(r"product|item|sku|categor|tag|plan|brand|project|team|dept|department", t):
            return "product" if re.search(r"product|item|sku", t) else "title"
        return "full_name"
    for pat, g in NAME_RULES:
        if pat.search(c):
            return g
    return None


# ---------------------------------------------------------------- fitting

def _q(v: Decimal, scale: int) -> Decimal:
    return v.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_UP)


def _num_bounds(ti: TypeInfo, cc: ColumnConstraint, default: tuple) -> tuple[Decimal, Decimal]:
    lo, hi = Decimal(default[0]), Decimal(default[1])
    if ti.kind == "int":
        m = 2 ** (ti.bits - 1)
        tlo, thi = Decimal(-m), Decimal(m - 1)
    elif ti.kind == "numeric" and ti.precision:
        mx = Decimal(10) ** (ti.precision - (ti.scale or 0)) - Decimal(1).scaleb(-(ti.scale or 0))
        tlo, thi = -mx, mx
    else:
        tlo, thi = Decimal(-10 ** 12), Decimal(10 ** 12)
    step = Decimal(1) if ti.kind == "int" or (ti.kind == "numeric" and not ti.scale) else Decimal(1).scaleb(-(ti.scale if ti.kind == "numeric" and ti.scale is not None else 2))
    if isinstance(cc.lo, Decimal):
        lo = cc.lo + (step if cc.lo_strict else 0)
        if cc.hi is None and hi < lo:
            hi = lo + (hi - Decimal(default[0])) + 100
    if isinstance(cc.hi, Decimal):
        hi = cc.hi - (step if cc.hi_strict else 0)
        if cc.lo is None and lo > hi:
            lo = hi - 100 if ti.kind != "int" else hi - 100
    lo, hi = max(lo, tlo), min(hi, thi)
    lo = min(lo, hi)
    return lo, hi


def _to_date(v: Any, ref: dt.date) -> Optional[dt.date]:
    if v == NOW:
        return ref
    if isinstance(v, str):
        try:
            return dt.datetime.fromisoformat(v).date()
        except ValueError:
            return None
    return None


def _fit_text(s: str, ti: TypeInfo, cc: ColumnConstraint, r: Random) -> str:
    if ti.length is not None and len(s) > ti.length:
        s = s[:ti.length].rstrip() or s[:ti.length]
    if cc.max_len is not None and len(s) > cc.max_len:
        s = s[:cc.max_len]
    need = max(cc.min_len or 0, 1 if ti.fixed else 0)
    while len(s) < need:
        s += r.choice("abcdefghijklmnopqrstuvwxyz")
    if ti.fixed and ti.length and len(s) < ti.length:
        s = s.ljust(ti.length)
    return s


# ---------------------------------------------------------------- builder

def build_generator(col_name: str, ti: TypeInfo, cc: ColumnConstraint, rule: dict | None, ctx: Ctx) -> Gen:
    rule = dict(rule or {})
    base = _build_scalar(col_name, ti, cc, rule, ctx)
    if ti.is_array and not rule.get("generator"):
        def arr(r: Random, i: int, row: dict):
            return [base(r, i * 7 + k, row) for k in range(r.randint(1, 3))]
        return arr
    return base


def _build_scalar(col: str, ti: TypeInfo, cc: ColumnConstraint, rule: dict, ctx: Ctx) -> Gen:
    g = rule.get("generator")
    ref = ctx.ref_date

    if g == "null":
        return lambda r, i, row: None
    if g == "constant":
        v = rule.get("value")
        return lambda r, i, row: v
    if g == "sequence":
        start, step = int(rule.get("start", 1)), int(rule.get("step", 1))
        return lambda r, i, row: start + i * step
    if g == "template":
        tpl = str(rule.get("template", "{i}"))
        return lambda r, i, row: tpl.replace("{i}", str(i + 1)).replace("{n}", str(i + 1)) \
            .replace("{first}", r.choice(FIRST)).replace("{last}", r.choice(LAST)) \
            .replace("{word}", r.choice(WORDS)).replace("{rand}", str(r.randint(1000, 9999)))
    if g == "choice":
        vals = list(rule.get("values") or [])
        if not vals:
            raise ValueError(f"column '{col}': choice generator needs 'values'")
        weights = rule.get("weights")
        if weights and len(weights) == len(vals):
            return lambda r, i, row: r.choices(vals, weights=weights, k=1)[0]
        return lambda r, i, row: r.choice(vals)

    # enum / CHECK allowed list
    allowed = None
    if ti.kind == "enum" and ti.enum_values:
        allowed = list(ti.enum_values)
    if cc.allowed:
        allowed = [a for a in allowed if a in cc.allowed] if allowed else list(cc.allowed)
    if allowed and not g:
        if ti.kind in ("int", "numeric", "float"):
            allowed = [Decimal(a) if ti.kind != "int" else int(Decimal(a)) for a in allowed]
        return lambda r, i, row: r.choice(allowed)

    if g in TEXT_GENS and ti.kind == "text":
        tg = TEXT_GENS[g]
        return lambda r, i, row: _fit_text(tg(r, i, {}), ti, cc, r)

    # numeric
    if ti.kind in ("int", "numeric", "float") or g in ("int", "float"):
        default = (1, 1000)
        if g in ("int", "float") and ("min" in rule or "max" in rule):
            default = (rule.get("min", 0), rule.get("max", 1000))
        else:
            for pat, d in NUM_RULES:
                if pat.search(col):
                    default = d; break
        lo, hi = _num_bounds(ti, cc, default)
        if "min" in rule:
            lo = max(lo, Decimal(str(rule["min"])))
        if "max" in rule:
            hi = min(hi, Decimal(str(rule["max"])))
        if lo > hi:
            lo = hi
        if ti.kind == "int" or g == "int":
            ilo, ihi = int(lo.to_integral_value(rounding="ROUND_CEILING")), int(hi.to_integral_value(rounding="ROUND_FLOOR"))
            return lambda r, i, row: r.randint(ilo, max(ilo, ihi))
        scale = ti.scale if (ti.kind == "numeric" and ti.scale is not None) else 2

        def num(r: Random, i: int, row: dict):
            v = Decimal(str(r.uniform(float(lo), float(hi))))
            v = _q(v, scale)
            v = min(max(v, lo), hi)
            return float(v) if ti.kind == "float" else v
        return num

    if ti.kind == "bool":
        return _bool
    if ti.kind == "uuid":
        return _uuid
    if ti.kind == "date" or ti.kind == "timestamp":
        lo_d, hi_d = _date_bounds(col, cc, ref, rule)
        span = max((hi_d - lo_d).days, 0)

        def date_g(r: Random, i: int, row: dict):
            d = lo_d + dt.timedelta(days=r.randint(0, span))
            if ti.kind == "date":
                return d
            t = dt.datetime.combine(d, dt.time(r.randint(0, 23), r.randint(0, 59), r.randint(0, 59)))
            if span == 0 and cc.hi == NOW and t.date() == ref:
                t = t.replace(hour=0)
            return t.replace(tzinfo=dt.timezone.utc) if ti.tz else t
        return date_g
    if ti.kind == "time":
        return lambda r, i, row: dt.time(r.randint(0, 23), r.randint(0, 59), r.randint(0, 59))
    if ti.kind == "json":
        return lambda r, i, row: {"id": i + 1, "tag": r.choice(WORDS), "score": r.randint(0, 100)}
    if ti.kind == "inet":
        return _ip
    if ti.kind == "bytea":
        return lambda r, i, row: bytes(r.getrandbits(8) for _ in range(8))
    if ti.kind == "interval":
        return lambda r, i, row: f"{r.randint(1, 30)} days"

    # text and unknown types
    name = g if g in TEXT_GENS else infer_name(ctx.table, col, ti)
    if name == "code":
        n = min(ti.length or cc.max_len or 8, 12)
        return lambda r, i, row: _fit_text("".join(r.choice(CODE_ALPHABET) for _ in range(n)), ti, cc, r)
    if name:
        tg = TEXT_GENS[name]
        return lambda r, i, row: _fit_text(tg(r, i, {}), ti, cc, r)
    maxlen = min(ti.length or cc.max_len or 60, 60)
    if maxlen < 12:
        def short(r: Random, i: int, row: dict):
            n = maxlen if ti.fixed else r.randint(1, maxlen)
            return _fit_text("".join(r.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(n)), ti, cc, r)
        return short

    def txt(r: Random, i: int, row: dict):
        return _fit_text(_sentence(r, 2, 6).rstrip("."), ti, cc, r)
    return txt


def _date_bounds(col: str, cc: ColumnConstraint, ref: dt.date, rule: dict) -> tuple[dt.date, dt.date]:
    lo, hi = ref - dt.timedelta(days=1825), ref
    for pat, spec in DATE_RULES:
        if pat.search(col):
            if spec[0] == "birth":
                lo, hi = dt.date(1950, 1, 1), dt.date(2005, 12, 31)
            elif spec[0] == "past":
                lo, hi = ref - dt.timedelta(days=spec[1]), ref
            else:
                lo, hi = ref, ref + dt.timedelta(days=spec[1])
            break
    if "min" in rule and (d := _to_date(str(rule["min"]), ref)):
        lo = d
    if "max" in rule and (d := _to_date(str(rule["max"]), ref)):
        hi = d
    cl, ch = _to_date(cc.lo, ref), _to_date(cc.hi, ref)
    if cl:
        lo = cl + dt.timedelta(days=1 if cc.lo_strict else 0)
        if hi < lo:
            hi = lo + dt.timedelta(days=365)
    if ch:
        hi = ch - dt.timedelta(days=1 if cc.hi_strict else 0)
        if lo > hi:
            lo = hi - dt.timedelta(days=365)
    return lo, hi
