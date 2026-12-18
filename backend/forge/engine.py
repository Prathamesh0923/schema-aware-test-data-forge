"""Deterministic, referentially consistent row generation."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from random import Random
from typing import Any, Optional

from .checks import ColumnConstraint, Comparison, ParsedChecks, parse_checks
from .generators import Ctx, build_generator
from .graph import Cut, OrderPlan, plan_order
from .model import ForeignKey, Schema, Table
from .plan import Plan, PlanError, validate_plan
from .types import TypeInfo, parse_type

MAX_ATTEMPTS = 40


@dataclass
class TableResult:
    name: str
    columns: list[str]                     # exported columns (generated columns excluded)
    rows: list[dict] = field(default_factory=list)
    requested: int = 0


@dataclass
class Result:
    seed: int
    order: OrderPlan
    tables: dict[str, TableResult]
    warnings: list[str]
    skipped: list[str]

    @property
    def total_rows(self) -> int:
        return sum(len(t.rows) for t in self.tables.values())


# ------------------------------------------------------------------ helpers

def _bump(rng: Random, base: Any, strict: bool) -> Any:
    if isinstance(base, dt.datetime):
        return base + dt.timedelta(hours=rng.randint(1 if strict else 0, 24 * 30))
    if isinstance(base, dt.date):
        return base + dt.timedelta(days=rng.randint(1 if strict else 0, 30))
    if isinstance(base, Decimal):
        return base + Decimal(rng.randint(1 if strict else 0, 50))
    if isinstance(base, float):
        return base + rng.randint(1 if strict else 0, 50)
    if isinstance(base, int) and not isinstance(base, bool):
        return base + rng.randint(1 if strict else 0, 50)
    return None


def _satisfied(a: Any, op: str, b: Any) -> Optional[bool]:
    try:
        return {">=": a >= b, ">": a > b, "<=": a <= b, "<": a < b, "=": a == b, "<>": a != b}[op]
    except TypeError:
        return None


def apply_comparisons(row: dict, comps: list[Comparison], rng: Random) -> None:
    """Repair column-vs-column CHECKs such as `end_date >= start_date`."""
    for c in comps:
        a, b = row.get(c.left), row.get(c.right)
        if a is None or b is None:
            continue
        ok = _satisfied(a, c.op, b)
        if ok is None or ok:
            continue
        strict = c.op in (">", "<")
        if c.op in (">=", ">"):
            new = _bump(rng, b, strict)
            if new is not None:
                row[c.left] = new
        elif c.op in ("<=", "<"):
            new = _bump(rng, a, strict)
            if new is not None:
                row[c.right] = new
        elif c.op == "=":
            row[c.left] = b
        elif c.op == "<>":
            new = _bump(rng, b, True)
            if new is not None:
                row[c.left] = new


# ------------------------------------------------------------------ engine

class Forge:
    def __init__(self, schema: Schema, plan: Plan):
        self.schema, self.plan = schema, plan
        errs = validate_plan(schema, plan)
        if errs:
            raise PlanError("; ".join(errs))
        try:
            self.ref_date = dt.date.fromisoformat(plan.reference_date)
        except ValueError as e:
            raise PlanError(f"reference_date: {e}")
        self.warnings: list[str] = []
        self.skipped = sorted(n for n in schema.tables if plan.table(n).skip)
        self.active = [n for n in sorted(schema.tables) if n not in self.skipped]
        self.order = plan_order(schema, self.active)
        self.cut_keys = {(c.edge.child, c.edge.fk.name) for c in self.order.cuts}
        self.counts = self._resolve_counts()
        self.out: dict[str, TableResult] = {}

    # ---- row counts
    def _resolve_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        visiting: set[str] = set()

        def resolve(n: str) -> int:
            if n in counts:
                return counts[n]
            if n in visiting:
                raise PlanError(f"row-count ratios form a loop through '{n}'")
            visiting.add(n)
            tp = self.plan.table(n)
            if tp.rows is not None:
                v = tp.rows
            elif tp.ratio:
                p = tp.ratio["parent"]
                if p not in self.active:
                    raise PlanError(f"{n}: ratio parent '{p}' is skipped")
                v = int(round(resolve(p) * float(tp.ratio["per_parent"])))
            else:
                v = self.plan.default_rows
            visiting.discard(n)
            counts[n] = v
            return v

        for n in self.active:
            resolve(n)
        return counts

    # ---- main
    def run(self) -> Result:
        for name in self.order.order:
            self.out[name] = self._gen_table(self.schema.tables[name])
        for cut in self.order.cuts:
            self._fill_cut(cut)
        for c in self.order.cycles:
            self.warnings.append("cycle between tables " + " -> ".join(c) + " resolved by deferred FK pass")
        return Result(self.plan.seed, self.order, self.out, self.warnings, self.skipped)

    # ---- per-table
    def _fk_info(self, t: Table) -> list[ForeignKey]:
        return [fk for fk in t.foreign_keys if (t.name, fk.name) not in self.cut_keys]

    def _ratio_fk(self, t: Table) -> Optional[tuple[ForeignKey, float]]:
        r = self.plan.table(t.name).ratio
        if not r:
            return None
        cands = [fk for fk in t.foreign_keys if fk.ref_table == r["parent"]]
        want = r.get("fk")
        if want:
            cands = [fk for fk in cands if fk.name == want or want in fk.columns] or cands
        return cands[0], float(r["per_parent"])

    def _gen_table(self, t: Table) -> TableResult:
        rng = Random(f"{self.plan.seed}|{t.name}")
        tp = self.plan.table(t.name)
        n = self.counts[t.name]
        parsed = parse_checks([c.expr for c in t.checks])
        for u in parsed.unparsed:
            self.warnings.append(f"{t.name}: CHECK not understood, values may violate it: {u}")
        cols = [c for c in t.columns if not c.generated]
        res = TableResult(t.name, [c.name for c in cols], requested=n)

        fks = self._fk_info(t)
        cut_cols = {c for fk in t.foreign_keys if (t.name, fk.name) in self.cut_keys for c in fk.columns}
        fk_cols = {c for fk in t.foreign_keys for c in fk.columns}
        uniq = t.unique_sets()
        single_unique = {u[0] for u in uniq if len(u) == 1}
        ratio_fk = self._ratio_fk(t)

        gens: dict[str, Any] = {}
        for c in cols:
            if c.name in fk_cols and not tp.columns.get(c.name):
                continue
            ti = parse_type(c.type, self.schema.enums)
            cc = parsed.columns.get(c.name, ColumnConstraint())
            rule = tp.columns.get(c.name)
            if (c.name in single_unique and ti.kind == "int" and not ti.is_array and not rule
                    and not cc.allowed):
                start = int(cc.lo) + (1 if cc.lo_strict else 0) if cc.lo is not None else 1
                gens[c.name] = (lambda s: lambda r, i, row: s + i)(start)
            else:
                gens[c.name] = build_generator(c.name, ti, cc, rule, Ctx(t.name, self.ref_date))

        # one-to-one FKs: every child needs a distinct parent
        perms: dict[str, list[int]] = {}
        for fk in fks:
            if any(list(fk.columns) == u or set(u) <= set(fk.columns) for u in uniq) and fk.ref_table != t.name:
                m = len(self.out[fk.ref_table].rows) if fk.ref_table in self.out else 0
                p = list(range(m)); rng.shuffle(p); perms[fk.name] = p

        seen: dict[tuple, set] = {tuple(u): set() for u in uniq}
        for i in range(n):
            row = None
            for attempt in range(MAX_ATTEMPTS):
                row = self._make_row(t, tp, cols, gens, fks, cut_cols, ratio_fk, perms, parsed, rng, i, attempt, res)
                if row is None:
                    break
                bad = self._collisions(row, seen)
                if not bad:
                    break
                if attempt >= 4:
                    self._mutate(row, bad, t, i, attempt, fk_cols, rng)
                    if not self._collisions(row, seen):
                        break
                row = None
            if row is None:
                if len(res.rows) < n:
                    self.warnings.append(
                        f"{t.name}: only {len(res.rows)} of {n} rows possible (unique/FK capacity exhausted)")
                break
            for u, s in seen.items():
                k = tuple(row[c] for c in u)
                if None not in k:
                    s.add(k)
            res.rows.append(row)
        return res

    def _collisions(self, row: dict, seen: dict[tuple, set]) -> list[tuple]:
        bad = []
        for u, s in seen.items():
            k = tuple(row.get(c) for c in u)
            if None not in k and k in s:
                bad.append(u)
        return bad

    def _mutate(self, row, bad, t, i, attempt, fk_cols, rng) -> None:
        for u in bad:
            for c in u:
                if c in fk_cols:
                    continue
                v = row[c]
                ti = parse_type(t.column(c).type, self.schema.enums)
                if isinstance(v, str):
                    suffix = str(i + 1 + attempt)
                    keep = (ti.length or 10 ** 6) - len(suffix)
                    row[c] = (v[:max(keep, 0)] + suffix) if ti.length else v + suffix
                elif isinstance(v, (int, Decimal)) and not isinstance(v, bool):
                    row[c] = v + (i + 1) + attempt
                break

    def _make_row(self, t, tp, cols, gens, fks, cut_cols, ratio_fk, perms, parsed, rng, i, attempt, res):
        row: dict[str, Any] = {}
        for c in cols:
            g = gens.get(c.name)
            if g is None:
                row[c.name] = None
                continue
            rule = tp.columns.get(c.name) or {}
            nr = rule.get("null_rate", 0.1 if c.nullable and c.name not in t.primary_key else 0.0)
            if c.nullable and nr and rng.random() < nr:
                row[c.name] = None
            else:
                row[c.name] = g(rng, i, row)
        apply_comparisons(row, parsed.comparisons, rng)

        for fk in fks:
            if all(tp.columns.get(c, {}).get("generator") for c in fk.columns):
                continue                             # user overrides the FK columns explicitly
            parent = fk.ref_table
            selfref = parent == t.name
            prows = res.rows if selfref else (self.out[parent].rows if parent in self.out else None)
            nullable = all(t.column(c).nullable for c in fk.columns)
            if prows is None:                         # parent skipped
                if not nullable:
                    raise PlanError(f"{t.name}.{','.join(fk.columns)} requires rows from skipped table '{parent}'")
                for c in fk.columns:
                    row[c] = None
                continue
            nr = (tp.columns.get(fk.columns[0]) or {}).get("null_rate", 0.1 if nullable else 0.0)
            if selfref:
                if not prows:
                    if nullable:
                        for c in fk.columns:
                            row[c] = None
                    else:
                        for c, rc in zip(fk.columns, fk.ref_columns):
                            row[c] = row[rc]          # first row references itself
                    continue
                if nullable and rng.random() < max(nr, 0.2):
                    for c in fk.columns:
                        row[c] = None
                    continue
            elif nullable and nr and rng.random() < nr:
                for c in fk.columns:
                    row[c] = None
                continue
            if not prows:
                if nullable:
                    for c in fk.columns:
                        row[c] = None
                    continue
                raise PlanError(f"{t.name}: parent table '{parent}' has no rows to reference")
            pr = self._pick_parent(fk, prows, ratio_fk, perms, rng, i, attempt)
            if pr is None:
                return None
            for c, rc in zip(fk.columns, fk.ref_columns):
                row[c] = pr[rc]
        for c in cut_cols:
            row[c] = None                            # filled in by the cycle pass
        return row

    def _pick_parent(self, fk, prows, ratio_fk, perms, rng, i, attempt):
        if fk.name in perms:
            p = perms[fk.name]
            return prows[p[i]] if i < len(p) else None
        if ratio_fk and ratio_fk[0] is fk and attempt == 0:
            idx = min(int(i / ratio_fk[1]), len(prows) - 1)
            return prows[idx]
        return prows[rng.randrange(len(prows))]

    # ---- cycle pass
    def _fill_cut(self, cut: Cut) -> None:
        e = cut.edge
        child, parent = self.out[e.child], self.out.get(e.parent)
        if parent is None or not child.rows:
            if not e.nullable(self.schema) and child.rows:
                self.warnings.append(f"{e.child}.{','.join(e.fk.columns)}: no parent rows in '{e.parent}'")
            return
        t = self.schema.tables[e.child]
        rng = Random(f"{self.plan.seed}|{e.child}|{e.fk.name}|cut")
        nullable = e.nullable(self.schema)
        nr = (self.plan.table(e.child).columns.get(e.fk.columns[0]) or {}).get("null_rate", 0.1 if nullable else 0.0)
        uniq_fk = any(set(u) <= set(e.fk.columns) for u in t.unique_sets())
        order = list(range(len(parent.rows)))
        rng.shuffle(order)
        ratio = self._ratio_fk(t)
        for i, row in enumerate(child.rows):
            if nullable and nr and rng.random() < nr:
                continue
            if uniq_fk:
                if i >= len(order):
                    continue
                pr = parent.rows[order[i]]
            elif ratio and ratio[0] is e.fk:
                pr = parent.rows[min(int(i / ratio[1]), len(parent.rows) - 1)]
            else:
                pr = parent.rows[rng.randrange(len(parent.rows))]
            for c, rc in zip(e.fk.columns, e.fk.ref_columns):
                row[c] = pr[rc]


def generate(schema: Schema, plan: Plan) -> Result:
    return Forge(schema, plan).run()
