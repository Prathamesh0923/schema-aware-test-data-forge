"""Generation plan: seed, row counts / ratios, per-column rules."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .graph import plan_order
from .model import Schema

GENERATORS = {
    "null", "constant", "sequence", "template", "choice", "int", "float", "first_name", "last_name",
    "full_name", "email", "username", "phone", "ssn", "city", "state", "country", "zip", "address",
    "company", "product", "word", "title", "sentence", "paragraph", "url", "ip", "uuid", "hex", "slug", "color",
}


class PlanError(ValueError):
    pass


@dataclass
class TablePlan:
    rows: Optional[int] = None
    ratio: Optional[dict] = None          # {"parent": str, "per_parent": float, "fk": optional fk name / column}
    skip: bool = False
    columns: dict[str, dict] = field(default_factory=dict)


@dataclass
class Plan:
    seed: int = 42
    default_rows: int = 20
    reference_date: str = "2026-01-01"    # fixed "now" so runs are reproducible
    mask_pii: bool = False
    tables: dict[str, TablePlan] = field(default_factory=dict)

    def table(self, name: str) -> TablePlan:
        return self.tables.get(name) or TablePlan()

    def to_dict(self) -> dict:
        return {
            "seed": self.seed, "default_rows": self.default_rows, "reference_date": self.reference_date,
            "mask_pii": self.mask_pii,
            "tables": {n: {k: v for k, v in {"rows": t.rows, "ratio": t.ratio, "skip": t.skip or None,
                                             "columns": t.columns or None}.items() if v is not None}
                       for n, t in self.tables.items()},
        }

    @staticmethod
    def from_dict(d: dict) -> "Plan":
        tables = {}
        for n, t in (d.get("tables") or {}).items():
            tables[n] = TablePlan(rows=t.get("rows"), ratio=t.get("ratio"), skip=bool(t.get("skip", False)),
                                  columns=dict(t.get("columns") or {}))
        return Plan(seed=int(d.get("seed", 42)), default_rows=int(d.get("default_rows", 20)),
                    reference_date=str(d.get("reference_date", "2026-01-01")),
                    mask_pii=bool(d.get("mask_pii", False)), tables=tables)


def default_plan(schema: Schema, seed: int = 42, default_rows: int = 20) -> Plan:
    """Roots get `default_rows`; single-parent children get a 3:1 ratio; multi-parent tables 2x."""
    order = plan_order(schema)
    in_cycle = {t for c in order.cycles for t in c}
    plan = Plan(seed=seed, default_rows=default_rows)
    for name in order.order:
        t = schema.tables[name]
        parents = []
        for fk in t.foreign_keys:
            if fk.ref_table != name and fk.ref_table not in parents:
                parents.append(fk.ref_table)
        if not parents or (name in in_cycle and any(p in in_cycle for p in parents)):
            plan.tables[name] = TablePlan(rows=default_rows)
        elif len(parents) == 1:
            one_to_one = any(fk.ref_table == parents[0] and any(set(u) <= set(fk.columns) for u in t.unique_sets())
                             for fk in t.foreign_keys)
            plan.tables[name] = TablePlan(ratio={"parent": parents[0], "per_parent": 1 if one_to_one else 3})
        else:
            plan.tables[name] = TablePlan(rows=default_rows * 2)
    return plan


def validate_plan(schema: Schema, plan: Plan) -> list[str]:
    """Return a list of human-readable problems (empty if the plan is valid)."""
    errs: list[str] = []
    for tname, tp in plan.tables.items():
        if tname not in schema.tables:
            errs.append(f"plan references unknown table '{tname}'")
            continue
        t = schema.tables[tname]
        cols = {c.name for c in t.columns}
        if tp.rows is not None and (not isinstance(tp.rows, int) or tp.rows < 0):
            errs.append(f"{tname}: rows must be a non-negative integer")
        if tp.ratio:
            p = tp.ratio.get("parent")
            if p not in schema.tables:
                errs.append(f"{tname}: ratio parent '{p}' is not a table")
            elif p == tname:
                errs.append(f"{tname}: ratio parent cannot be itself")
            else:
                try:
                    if float(tp.ratio.get("per_parent", 0)) <= 0:
                        raise ValueError
                except (TypeError, ValueError):
                    errs.append(f"{tname}: ratio.per_parent must be a positive number")
                if not [fk for fk in t.foreign_keys if fk.ref_table == p]:
                    errs.append(f"{tname}: has no foreign key to ratio parent '{p}'")
        for cname, rule in tp.columns.items():
            if cname not in cols:
                errs.append(f"{tname}.{cname}: unknown column")
                continue
            g = rule.get("generator")
            if g is not None and g not in GENERATORS:
                errs.append(f"{tname}.{cname}: unknown generator '{g}'")
            nr = rule.get("null_rate")
            if nr is not None and not (isinstance(nr, (int, float)) and 0 <= nr <= 1):
                errs.append(f"{tname}.{cname}: null_rate must be between 0 and 1")
            if g == "choice" and not rule.get("values"):
                errs.append(f"{tname}.{cname}: choice generator needs 'values'")
    return errs
