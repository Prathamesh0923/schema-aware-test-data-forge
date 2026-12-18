"""Plain-data schema model, JSON round-trippable."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class Column:
    name: str
    type: str                      # as printed by format_type(), e.g. "character varying(50)"
    nullable: bool = True
    default: Optional[str] = None
    identity: Optional[str] = None  # "always" | "by_default" | None
    generated: bool = False         # GENERATED ALWAYS AS (...) STORED


@dataclass
class ForeignKey:
    name: str
    columns: list[str]
    ref_table: str
    ref_columns: list[str]
    deferrable: bool = False
    initially_deferred: bool = False


@dataclass
class UniqueConstraint:
    name: str
    columns: list[str]


@dataclass
class CheckConstraint:
    name: str
    expr: str                       # pg_get_constraintdef text, e.g. "CHECK ((age >= 18))"


@dataclass
class Table:
    name: str
    columns: list[Column] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    uniques: list[UniqueConstraint] = field(default_factory=list)
    foreign_keys: list[ForeignKey] = field(default_factory=list)
    checks: list[CheckConstraint] = field(default_factory=list)

    def column(self, name: str) -> Column:
        for c in self.columns:
            if c.name == name:
                return c
        raise KeyError(f"{self.name}.{name}")

    def unique_sets(self) -> list[list[str]]:
        sets = [list(u.columns) for u in self.uniques]
        if self.primary_key:
            sets.insert(0, list(self.primary_key))
        return sets


@dataclass
class Schema:
    name: str = "public"
    tables: dict[str, Table] = field(default_factory=dict)
    enums: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Schema":
        tables: dict[str, Table] = {}
        for tname, t in (d.get("tables") or {}).items():
            tables[tname] = Table(
                name=t.get("name", tname),
                columns=[Column(**c) for c in t.get("columns", [])],
                primary_key=list(t.get("primary_key", [])),
                uniques=[UniqueConstraint(**u) for u in t.get("uniques", [])],
                foreign_keys=[ForeignKey(**f) for f in t.get("foreign_keys", [])],
                checks=[CheckConstraint(**c) for c in t.get("checks", [])],
            )
        return Schema(name=d.get("name", "public"), tables=tables,
                      enums={k: list(v) for k, v in (d.get("enums") or {}).items()})
