"""Parse Postgres type strings (format_type output) into a small TypeInfo."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


@dataclass
class TypeInfo:
    kind: str                      # int float numeric text bool date timestamp time uuid json inet bytea enum interval other
    bits: int = 32                 # ints
    length: Optional[int] = None   # varchar(n)/char(n)
    fixed: bool = False            # char(n) is blank padded
    precision: Optional[int] = None
    scale: Optional[int] = None
    is_array: bool = False
    tz: bool = False
    enum_values: Optional[list[str]] = None
    raw: str = ""


_PARAMS = re.compile(r"\(([^)]*)\)")


def parse_type(raw: str, enums: dict[str, list[str]] | None = None) -> TypeInfo:
    enums = enums or {}
    t = raw.strip()
    is_array = t.endswith("[]")
    if is_array:
        t = t[:-2].strip()
    t = t.strip('"')
    if "." in t and t.split(".")[-1] in enums:      # schema-qualified enum
        t = t.split(".")[-1].strip('"')
    params: list[int] = []
    m = _PARAMS.search(t)
    if m:
        params = [int(p) for p in m.group(1).split(",") if p.strip().isdigit()]
        t = (t[:m.start()] + t[m.end():]).strip()
    tl = " ".join(t.lower().split())
    info = TypeInfo(kind="other", is_array=is_array, raw=raw)
    if t in enums:
        info.kind, info.enum_values = "enum", list(enums[t])
    elif tl in ("smallint", "int2", "smallserial"):
        info.kind, info.bits = "int", 16
    elif tl in ("integer", "int", "int4", "serial"):
        info.kind, info.bits = "int", 32
    elif tl in ("bigint", "int8", "bigserial"):
        info.kind, info.bits = "int", 64
    elif tl in ("numeric", "decimal", "money"):
        info.kind = "numeric"
        if tl == "money":
            info.precision, info.scale = 18, 2
        else:
            info.precision = params[0] if params else None
            info.scale = params[1] if len(params) > 1 else (0 if params else None)
    elif tl in ("real", "float4", "double precision", "float8", "float"):
        info.kind = "float"
    elif tl in ("character varying", "varchar"):
        info.kind, info.length = "text", (params[0] if params else None)
    elif tl in ("character", "char", "bpchar"):
        info.kind, info.length, info.fixed = "text", (params[0] if params else 1), True
    elif tl in ("text", "citext", "name"):
        info.kind = "text"
    elif tl in ("boolean", "bool"):
        info.kind = "bool"
    elif tl == "date":
        info.kind = "date"
    elif tl.startswith("timestamp"):
        info.kind, info.tz = "timestamp", "with time zone" in tl or tl == "timestamptz"
    elif tl.startswith("time"):
        info.kind, info.tz = "time", "with time zone" in tl or tl == "timetz"
    elif tl == "uuid":
        info.kind = "uuid"
    elif tl in ("json", "jsonb"):
        info.kind = "json"
    elif tl in ("inet", "cidr"):
        info.kind = "inet"
    elif tl == "bytea":
        info.kind = "bytea"
    elif tl == "interval":
        info.kind = "interval"
    return info
