import csv
import io

from forge.engine import generate
from forge.export import preview, sql_literal, to_csv_files, to_sql
from forge.masking import is_pii_column, mask_value
from forge.plan import default_plan


def run(shop, **kw):
    plan = default_plan(shop, seed=11, default_rows=8)
    return generate(shop, plan)


def test_sql_structure_and_cycle_updates(shop):
    sql = to_sql(run(shop), shop)
    assert sql.startswith("-- Generated") and sql.rstrip().endswith("COMMIT;")
    assert sql.index('INSERT INTO "public"."departments"') < sql.index('INSERT INTO "public"."employees"')
    assert 'UPDATE "public"."departments" SET "head_id"' in sql
    assert sql.index("UPDATE") > sql.index('INSERT INTO "public"."employees"')
    assert "setval(" in sql


def test_sql_is_reproducible(shop):
    assert to_sql(run(shop), shop) == to_sql(run(shop), shop)


def test_deferred_cycle_sets_constraints(strict_cycle):
    from forge.plan import Plan
    sql = to_sql(generate(strict_cycle, Plan(seed=1, default_rows=3)), strict_cycle)
    assert "SET CONSTRAINTS ALL DEFERRED;" in sql


def test_csv_files_and_load_script(shop):
    files = to_csv_files(run(shop), shop)
    assert "load.sql" in files and "fixups.sql" in files
    cust = next(v for k, v in files.items() if k.endswith("_customers.csv"))
    rows = list(csv.reader(io.StringIO(cust)))
    assert rows[0][0] == "id" and len(rows) == 9
    assert "\\copy" in files["load.sql"]
    dept = next(v for k, v in files.items() if k.endswith("_departments.csv"))
    assert all(r[2] == "\\N" for r in list(csv.reader(io.StringIO(dept)))[1:])   # nulled, fixed by fixups.sql


def test_literal_escaping():
    assert sql_literal("O'Brien") == "'O''Brien'"
    assert sql_literal(None) == "NULL" and sql_literal(True) == "TRUE"
    assert sql_literal(["a", 'b"c']) == "'{\"a\",\"b\\\"c\"}'"


def test_pii_masking(shop):
    assert is_pii_column("email") and is_pii_column("phone") and not is_pii_column("quantity")
    assert mask_value("jane.doe@example.com") == "j***@example.com"
    assert mask_value("jane.doe12@example.com") == "j***12@example.com"
    res = run(shop)
    masked = to_sql(res, shop, mask=True)
    clear = res.tables["customers"].rows[0]["first_name"]
    assert f"'{clear}'" not in masked.split("-- departments")[0].split("INSERT INTO \"public\".\"customers\"")[1][:300]
    assert "***" in masked


def test_preview_shape(shop):
    p = preview(run(shop), shop, sample=2)
    assert p["order"][0] in p["tables"] and len(p["tables"]["customers"]["rows"]) == 2
    assert p["cuts"][0]["mode"] == "nullable" and "email" in p["tables"]["customers"]["pii_columns"]


def test_masked_unique_emails_stay_unique(shop):
    res = run(shop)
    sql = to_sql(res, shop, mask=True)
    import re
    emails = re.findall(r"'([^']*\*\*\*[^']*@example\.[a-z]+)'", sql.split("-- departments")[0])
    assert len(emails) == len(set(emails)) == 8
