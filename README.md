![Schema-Aware Test Data Forge](docs/ui.png)

![Schema-Aware Test Data Forge](docs/card.png)

# Schema-Aware Test Data Forge

Introspects a PostgreSQL schema (tables, foreign keys, constraints, enums) and generates realistic,
referentially consistent seed data in dependency order. Runs are reproducible from a seed, can be
previewed as a dry run, exported as SQL or CSV, and are PII-safe by construction.

## Features

- **Reflection** from the Postgres catalogs (`pg_class`, `pg_constraint`, `pg_enum`…). Read-only; no table data is read.
- **FK dependency graph** with deterministic topological order.
  - Self-references (`employees.manager_id`) are handled natively.
  - Multi-table cycles are broken on a **nullable FK** (insert `NULL`, then a second-pass `UPDATE`).
    If every FK in the cycle is `NOT NULL`, the FK is **deferred** (`SET CONSTRAINTS ALL DEFERRED`, needs `DEFERRABLE` constraints).
- **Column-aware generators** honoring `NOT NULL`, `UNIQUE`/PK (incl. composite and 1:1), enums, `varchar(n)`/`char(n)`,
  `numeric(p,s)`, integer widths and `CHECK` constraints (ranges, `IN`/`ANY(ARRAY)`, length, `col >= other_col`, `x IS NULL OR …`).
  CHECKs that cannot be parsed are reported as warnings, never silently ignored.
- **Plan**: seed, default rows, per-table fixed row counts or **ratios to a parent** (`orders = 4 per customer`),
  skipped tables, per-column generator rules and null rates.
- **Deterministic**: every table gets its own RNG derived from `seed` + table name, and "now" is a fixed `reference_date`.
  Same schema + plan + seed → byte-identical output.
- **PII-safe**: emails use reserved `example.com/.org/.net`, phones use fictional `555-01xx`, SSNs use never-issued `9xx`,
  IPs use documentation ranges. Optional `--mask-pii` masks PII-looking columns (`j***12@example.com`) in output.
- **Dry run**, **SQL** export (batched `INSERT`s, `setval` for serial/identity keys), **CSV** export (one file per table + `load.sql` with `\copy`).
- **Next.js UI** to load a schema, edit the plan, preview sample rows and download exports.

## Tech stack

Python 3.12 · FastAPI · psycopg 3 · pytest — Next.js 14 · React 18 · TypeScript.
No paid services and no external data sources.

## Setup

```bash
# backend
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# frontend
cd ../frontend
npm install
```

Optional: `cp .env.example .env` at the project root and set `FORGE_DATABASE_URL` (placeholder values only; use a read-only role on a dev database).
Export it in your shell (`set -a; source .env; set +a`) — the app reads plain environment variables.

## Run

```bash
# API  (from backend/)
python -m forge serve --port 8000

# UI   (from frontend/)
npm run dev          # http://localhost:3000, proxies /api/* to FORGE_API_URL (default http://127.0.0.1:8000)
```

The UI opens with the built-in sample shop schema (`examples/shop.sql`), so it works without a database.

## CLI examples (run from `backend/`)

```bash
# 1. reflect a database (read-only) into JSON
python -m forge introspect --dsn "$FORGE_DATABASE_URL" --schema public -o schema.json

# 2. write a default plan (roots get --rows, children get ratios) and edit it
python -m forge plan schema.json --seed 7 --rows 50 -o plan.json

# 3. dry run: insert order, cycle handling, warnings, 3 sample rows per table
python -m forge generate schema.json plan.json --dry-run --sample 3

# 4. export
python -m forge generate schema.json plan.json -o seed.sql
python -m forge generate schema.json plan.json --format csv -o out_csv/ --mask-pii
psql "$TARGET_DB" -f seed.sql            # load into a scratch database

# no database handy? use the built-in sample schema
python -m forge generate sample --dry-run
```

### Plan file

```json
{
  "seed": 7,
  "default_rows": 50,
  "reference_date": "2026-01-01",
  "mask_pii": false,
  "tables": {
    "customers": { "rows": 100,
      "columns": {
        "age":    { "generator": "int", "min": 21, "max": 65, "null_rate": 0 },
        "phone":  { "generator": "null" },
        "tier":   { "generator": "choice", "values": ["free", "pro"], "weights": [8, 2] }
      } },
    "orders":      { "ratio": { "parent": "customers", "per_parent": 4 } },
    "order_items": { "ratio": { "parent": "orders", "per_parent": 2.5 } },
    "audit_log":   { "skip": true }
  }
}
```

Generators: `constant`, `choice`, `template` (`{i}`, `{first}`, `{last}`, `{word}`, `{rand}`), `sequence`, `int`, `float`, `null`,
and text kinds `first_name last_name full_name email username phone ssn city state country zip address company product word title sentence paragraph url ip uuid hex slug color`.
Without a rule, the generator is chosen from enum/CHECK values, then the column name (`email`, `price`, `created_at`…), then the type.
A skipped table is only allowed if the FKs pointing at it are nullable.

### Loading the output

- SQL is one transaction. Nullable cycle FKs are inserted as `NULL` and fixed with `UPDATE`s at the end.
- NOT NULL cycles need `DEFERRABLE` FKs (`ALTER TABLE … ALTER CONSTRAINT … DEFERRABLE`), otherwise a warning is shown.
- CSV: run `psql -f load.sql` from the export directory (`\copy` in order, then `fixups.sql` if there were cycles). NULL is written as `\N`.
- `GENERATED ALWAYS` columns are omitted; `IDENTITY ALWAYS` columns use `OVERRIDING SYSTEM VALUE`.

## Tests

```bash
cd backend && python -m pytest
```

Covers graph ordering and cycle breaking, CHECK parsing, constraint satisfaction (FK/unique/NOT NULL/length/enum/CHECK),
determinism, ratios, SQL/CSV export, masking, catalog-row mapping and the HTTP API. They need no database.

## Layout

```
backend/forge/   model, introspect, graph, checks, generators, plan, engine, export, masking, cli, api
backend/tests/   pytest suite
frontend/        Next.js UI (app/, components/, lib/)
examples/shop.sql  sample schema with a cycle, self-reference, enum, 1:1 and composite PK
```

## Limitations

- One Postgres schema per run; FKs to other schemas are treated as unconstrained.
- Complex CHECK expressions (regex, function calls, multi-column arithmetic) are not solved — they are listed as warnings.
- The tool never writes to a database; load the exported files yourself.