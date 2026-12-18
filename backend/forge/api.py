"""HTTP API for the Next.js UI."""
from __future__ import annotations

import io
import os
import zipfile

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field

from .engine import generate
from .export import preview, to_csv_files, to_sql
from .graph import plan_order
from .introspect import introspect
from .model import Schema
from .plan import Plan, PlanError, default_plan
from .samples import shop_schema

MAX_PREVIEW_ROWS = 200_000

app = FastAPI(title="Schema-Aware Test Data Forge", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=[os.environ.get("FORGE_CORS_ORIGIN", "http://localhost:3000")],
                   allow_methods=["*"], allow_headers=["*"])


class IntrospectReq(BaseModel):
    dsn: str | None = None            # falls back to $FORGE_DATABASE_URL
    schema_name: str = Field("public", alias="schema")


class GenReq(BaseModel):
    schema_: dict = Field(alias="schema")
    plan: dict
    sample: int = 5
    mask: bool | None = None
    format: str = "sql"


def _parse(req: GenReq) -> tuple[Schema, Plan]:
    try:
        return Schema.from_dict(req.schema_), Plan.from_dict(req.plan)
    except (TypeError, KeyError, ValueError) as e:
        raise HTTPException(422, f"invalid schema or plan: {e}")


def _run(req: GenReq):
    schema, plan = _parse(req)
    try:
        res = generate(schema, plan)
    except PlanError as e:
        raise HTTPException(422, str(e))
    return schema, plan, res


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/sample-schema")
def sample_schema() -> dict:
    return shop_schema().to_dict()


@app.post("/api/introspect")
def api_introspect(req: IntrospectReq) -> dict:
    dsn = req.dsn or os.environ.get("FORGE_DATABASE_URL")
    if not dsn:
        raise HTTPException(400, "no DSN given and FORGE_DATABASE_URL is not set")
    try:
        return introspect(dsn, req.schema_name).to_dict()
    except Exception as e:  # connection / permission errors: report the type only, never the DSN
        raise HTTPException(502, f"introspection failed ({type(e).__name__})")


@app.post("/api/default-plan")
def api_default_plan(body: dict) -> dict:
    schema = Schema.from_dict(body["schema"])
    return default_plan(schema, int(body.get("seed", 42)), int(body.get("default_rows", 20))).to_dict()


@app.post("/api/order")
def api_order(body: dict) -> dict:
    p = plan_order(Schema.from_dict(body["schema"]))
    return {"order": p.order, "cycles": p.cycles,
            "cuts": [{"table": c.edge.child, "parent": c.edge.parent, "columns": c.edge.fk.columns,
                      "mode": c.mode} for c in p.cuts]}


@app.post("/api/preview")
def api_preview(req: GenReq) -> dict:
    schema, plan = _parse(req)
    try:
        from .engine import Forge
        forge = Forge(schema, plan)
        if sum(forge.counts.values()) > MAX_PREVIEW_ROWS:
            raise HTTPException(413, f"preview limited to {MAX_PREVIEW_ROWS} rows; export from the CLI instead")
        res = forge.run()
    except PlanError as e:
        raise HTTPException(422, str(e))
    return preview(res, schema, max(1, min(req.sample, 100)), plan.mask_pii if req.mask is None else req.mask)


@app.post("/api/export")
def api_export(req: GenReq) -> Response:
    schema, plan, res = _run(req)
    mask = plan.mask_pii if req.mask is None else req.mask
    if req.format == "csv":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, body in to_csv_files(res, schema, mask).items():
                z.writestr(name, body)
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": "attachment; filename=forge_csv.zip"})
    if req.format != "sql":
        raise HTTPException(422, "format must be 'sql' or 'csv'")
    return PlainTextResponse(to_sql(res, schema, mask), headers={
        "Content-Disposition": "attachment; filename=forge_seed.sql"})
