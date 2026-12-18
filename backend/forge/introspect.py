"""Reflect a PostgreSQL schema from the system catalogs (read-only, no table data is read)."""
from __future__ import annotations

from typing import Any, Iterable

from .model import (Column, ForeignKey, Schema, Table, UniqueConstraint, CheckConstraint)

Q_TABLES = """
SELECT c.oid::bigint AS oid, c.relname AS name
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %(schema)s AND c.relkind IN ('r', 'p') AND NOT c.relispartition
ORDER BY c.relname
"""

Q_COLUMNS = """
SELECT a.attrelid::bigint AS table_oid, a.attnum AS num, a.attname AS name,
       format_type(a.atttypid, a.atttypmod) AS type, a.attnotnull AS notnull,
       pg_get_expr(d.adbin, d.adrelid) AS "default",
       a.attidentity AS identity, a.attgenerated AS generated
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE n.nspname = %(schema)s AND c.relkind IN ('r', 'p')
  AND a.attnum > 0 AND NOT a.attisdropped
ORDER BY a.attrelid, a.attnum
"""

Q_CONSTRAINTS = """
SELECT con.conname AS name, con.contype AS type, con.conrelid::bigint AS table_oid,
       con.confrelid::bigint AS ref_oid,
       (SELECT array_agg(att.attname ORDER BY k.ord)
          FROM unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord)
          JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = k.attnum) AS columns,
       (SELECT array_agg(att.attname ORDER BY k.ord)
          FROM unnest(con.confkey) WITH ORDINALITY AS k(attnum, ord)
          JOIN pg_attribute att ON att.attrelid = con.confrelid AND att.attnum = k.attnum) AS ref_columns,
       con.condeferrable AS deferrable, con.condeferred AS deferred,
       pg_get_constraintdef(con.oid) AS definition
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %(schema)s AND con.contype IN ('p', 'u', 'f', 'c')
ORDER BY con.conname
"""

Q_ENUMS = """
SELECT t.typname AS name, e.enumlabel AS label
FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid
JOIN pg_namespace n ON n.oid = t.typnamespace
WHERE n.nspname = %(schema)s
ORDER BY t.typname, e.enumsortorder
"""


def build_schema(name: str, tables: Iterable[dict], columns: Iterable[dict],
                 constraints: Iterable[dict], enums: Iterable[dict]) -> Schema:
    """Pure function: assemble a Schema from catalog rows (unit-testable without a database)."""
    by_oid: dict[int, Table] = {}
    schema = Schema(name=name)
    for t in tables:
        tb = Table(name=t["name"])
        by_oid[t["oid"]] = tb
        schema.tables[tb.name] = tb
    for c in columns:
        tb = by_oid.get(c["table_oid"])
        if tb is None:
            continue
        ident = {"a": "always", "d": "by_default"}.get(c.get("identity") or "")
        tb.columns.append(Column(
            name=c["name"], type=c["type"], nullable=not c["notnull"],
            default=c.get("default"), identity=ident,
            generated=(c.get("generated") or "") == "s"))
    for con in constraints:
        tb = by_oid.get(con["table_oid"])
        if tb is None:
            continue
        kind = con["type"]
        if kind == "p":
            tb.primary_key = list(con["columns"])
        elif kind == "u":
            tb.uniques.append(UniqueConstraint(con["name"], list(con["columns"])))
        elif kind == "c":
            tb.checks.append(CheckConstraint(con["name"], con["definition"]))
        elif kind == "f":
            ref = by_oid.get(con["ref_oid"])
            if ref is None:
                continue  # references a table in another schema; treated as unconstrained
            tb.foreign_keys.append(ForeignKey(
                name=con["name"], columns=list(con["columns"]), ref_table=ref.name,
                ref_columns=list(con["ref_columns"]), deferrable=bool(con["deferrable"]),
                initially_deferred=bool(con["deferred"])))
    for e in enums:
        schema.enums.setdefault(e["name"], []).append(e["label"])
    return schema


def introspect(dsn: str, schema_name: str = "public") -> Schema:
    """Connect read-only and reflect `schema_name`."""
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as conn:
        conn.read_only = True
        p: dict[str, Any] = {"schema": schema_name}
        tables = conn.execute(Q_TABLES, p).fetchall()
        columns = conn.execute(Q_COLUMNS, p).fetchall()
        constraints = conn.execute(Q_CONSTRAINTS, p).fetchall()
        enums = conn.execute(Q_ENUMS, p).fetchall()
    return build_schema(schema_name, tables, columns, constraints, enums)
