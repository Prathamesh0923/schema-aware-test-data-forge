"""Command line interface: introspect | plan | generate | serve."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .engine import generate
from .export import preview, to_csv_files, to_sql
from .introspect import introspect
from .model import Schema
from .plan import Plan, PlanError, default_plan
from .samples import shop_schema


def _load_schema(path: str) -> Schema:
    if path == "sample":
        return shop_schema()
    return Schema.from_dict(json.loads(Path(path).read_text()))


def _print_preview(p: dict) -> None:
    print(f"seed={p['seed']}  total rows={p['total_rows']}")
    print("insert order: " + " -> ".join(p["order"]))
    for c in p["cuts"]:
        print(f"  cycle break: {c['table']}.{','.join(c['columns'])} -> {c['parent']} ({c['mode']})")
    for w in p["warnings"]:
        print(f"  warning: {w}")
    for name in p["order"]:
        t = p["tables"][name]
        print(f"\n[{name}] {t['generated']}/{t['requested']} rows")
        for r in t["rows"]:
            print("  " + json.dumps(r, default=str))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="forge", description="Schema-aware test data forge")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("introspect", help="reflect a Postgres schema into JSON (read-only)")
    a.add_argument("--dsn", help="connection string (default: $FORGE_DATABASE_URL)")
    a.add_argument("--schema", default="public")
    a.add_argument("-o", "--output", default="-")

    a = sub.add_parser("plan", help="write a default generation plan for a schema")
    a.add_argument("schema", help="schema.json or 'sample'")
    a.add_argument("--seed", type=int, default=42)
    a.add_argument("--rows", type=int, default=20, help="rows for root tables")
    a.add_argument("-o", "--output", default="-")

    a = sub.add_parser("generate", help="generate data (dry-run preview, SQL or CSV)")
    a.add_argument("schema", help="schema.json or 'sample'")
    a.add_argument("plan", nargs="?", help="plan.json (default: built from the schema)")
    a.add_argument("--seed", type=int, help="override plan seed")
    a.add_argument("--format", choices=["sql", "csv"], default="sql")
    a.add_argument("-o", "--output", help="output file (sql) or directory (csv); '-' = stdout for sql")
    a.add_argument("--dry-run", action="store_true", help="print order, counts and sample rows; write nothing")
    a.add_argument("--sample", type=int, default=3, help="rows per table shown in dry-run")
    a.add_argument("--mask-pii", action="store_true", help="mask PII-looking columns in the output")

    a = sub.add_parser("serve", help="run the HTTP API used by the Next.js UI")
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=8000)

    args = ap.parse_args(argv)
    try:
        if args.cmd == "introspect":
            dsn = args.dsn or os.environ.get("FORGE_DATABASE_URL")
            if not dsn:
                ap.error("no --dsn and FORGE_DATABASE_URL is not set")
            text = json.dumps(introspect(dsn, args.schema).to_dict(), indent=2)
            _write(args.output, text)
        elif args.cmd == "plan":
            plan = default_plan(_load_schema(args.schema), args.seed, args.rows)
            _write(args.output, json.dumps(plan.to_dict(), indent=2))
        elif args.cmd == "generate":
            schema = _load_schema(args.schema)
            plan = Plan.from_dict(json.loads(Path(args.plan).read_text())) if args.plan else default_plan(schema)
            if args.seed is not None:
                plan.seed = args.seed
            mask = args.mask_pii or plan.mask_pii
            result = generate(schema, plan)
            if args.dry_run:
                _print_preview(preview(result, schema, args.sample, mask))
            elif args.format == "sql":
                _write(args.output or "-", to_sql(result, schema, mask))
            else:
                out = Path(args.output or "forge_csv")
                out.mkdir(parents=True, exist_ok=True)
                for name, body in to_csv_files(result, schema, mask).items():
                    (out / name).write_text(body)
                print(f"wrote {len(to_csv_files(result, schema, mask))} files to {out}", file=sys.stderr)
            for w in result.warnings:
                print(f"warning: {w}", file=sys.stderr)
        elif args.cmd == "serve":
            import uvicorn
            from .api import app
            uvicorn.run(app, host=args.host, port=args.port)
    except (PlanError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


def _write(path: str, text: str) -> None:
    if path == "-":
        sys.stdout.write(text if text.endswith("\n") else text + "\n")
    else:
        Path(path).write_text(text if text.endswith("\n") else text + "\n")
        print(f"wrote {path}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
