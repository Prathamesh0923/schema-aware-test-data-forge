from fastapi.testclient import TestClient

from forge.api import app
from forge.introspect import build_schema


def test_build_schema_from_catalog_rows():
    tables = [{"oid": 1, "name": "users"}, {"oid": 2, "name": "posts"}]
    columns = [
        {"table_oid": 1, "name": "id", "type": "integer", "notnull": True, "default": "nextval('s'::regclass)", "identity": "", "generated": ""},
        {"table_oid": 2, "name": "id", "type": "integer", "notnull": True, "default": None, "identity": "a", "generated": ""},
        {"table_oid": 2, "name": "user_id", "type": "integer", "notnull": False, "default": None, "identity": "", "generated": ""},
        {"table_oid": 2, "name": "kind", "type": "post_kind", "notnull": True, "default": None, "identity": "", "generated": "s"},
    ]
    cons = [
        {"name": "users_pkey", "type": "p", "table_oid": 1, "ref_oid": 0, "columns": ["id"], "ref_columns": None, "deferrable": False, "deferred": False, "definition": ""},
        {"name": "posts_user_fk", "type": "f", "table_oid": 2, "ref_oid": 1, "columns": ["user_id"], "ref_columns": ["id"], "deferrable": True, "deferred": False, "definition": ""},
        {"name": "posts_chk", "type": "c", "table_oid": 2, "ref_oid": 0, "columns": [], "ref_columns": None, "deferrable": False, "deferred": False, "definition": "CHECK ((id > 0))"},
        {"name": "other_schema_fk", "type": "f", "table_oid": 2, "ref_oid": 99, "columns": ["user_id"], "ref_columns": ["id"], "deferrable": False, "deferred": False, "definition": ""},
    ]
    enums = [{"name": "post_kind", "label": "a"}, {"name": "post_kind", "label": "b"}]
    s = build_schema("public", tables, columns, cons, enums)
    assert s.tables["users"].primary_key == ["id"]
    posts = s.tables["posts"]
    assert posts.column("id").identity == "always" and posts.column("kind").generated
    assert [fk.ref_table for fk in posts.foreign_keys] == ["users"] and posts.foreign_keys[0].deferrable
    assert posts.checks[0].expr == "CHECK ((id > 0))"
    assert s.enums == {"post_kind": ["a", "b"]}


def test_schema_json_roundtrip(shop):
    from forge.model import Schema
    assert Schema.from_dict(shop.to_dict()).to_dict() == shop.to_dict()


def test_api_end_to_end(shop):
    c = TestClient(app)
    schema = c.get("/api/sample-schema").json()
    plan = c.post("/api/default-plan", json={"schema": schema, "seed": 3, "default_rows": 6}).json()
    assert plan["seed"] == 3
    r = c.post("/api/preview", json={"schema": schema, "plan": plan, "sample": 2})
    assert r.status_code == 200 and r.json()["total_rows"] > 0
    sql = c.post("/api/export", json={"schema": schema, "plan": plan, "format": "sql"})
    assert sql.status_code == 200 and "INSERT INTO" in sql.text
    z = c.post("/api/export", json={"schema": schema, "plan": plan, "format": "csv"})
    assert z.headers["content-type"] == "application/zip"
    bad = c.post("/api/preview", json={"schema": schema, "plan": {"tables": {"zzz": {"rows": 1}}}})
    assert bad.status_code == 422
