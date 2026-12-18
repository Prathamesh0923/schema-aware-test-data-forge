import datetime as dt
from decimal import Decimal

import pytest

from forge.engine import generate
from forge.plan import Plan, PlanError, TablePlan, default_plan


def gen(schema, **kw):
    plan = default_plan(schema, seed=kw.pop("seed", 7), default_rows=kw.pop("rows", 15))
    for k, v in kw.items():
        setattr(plan, k, v)
    return plan, generate(schema, plan)


def test_foreign_keys_are_consistent(shop):
    _, res = gen(shop)
    for t in shop.tables.values():
        for fk in t.foreign_keys:
            parent = {tuple(r[c] for c in fk.ref_columns) for r in res.tables[fk.ref_table].rows}
            for r in res.tables[t.name].rows:
                key = tuple(r[c] for c in fk.columns)
                if None not in key:
                    assert key in parent, (t.name, fk.name, key)


def test_not_null_unique_and_pk(shop):
    _, res = gen(shop)
    for t in shop.tables.values():
        rows = res.tables[t.name].rows
        for c in t.columns:
            if not c.nullable:
                assert all(r[c.name] is not None for r in rows), (t.name, c.name)
        for u in t.unique_sets():
            keys = [tuple(r[c] for c in u) for r in rows if None not in tuple(r[c] for c in u)]
            assert len(keys) == len(set(keys)), (t.name, u)


def test_length_enum_and_check_constraints(shop):
    _, res = gen(shop, rows=40)
    for r in res.tables["customers"].rows:
        assert len(r["first_name"]) <= 40 and len(r["email"]) <= 120
        assert r["age"] is None or 18 <= r["age"] <= 99
        assert r["email"].endswith(("example.com", "example.org", "example.net"))   # PII-safe domains
    for r in res.tables["products"].rows:
        assert len(r["sku"]) == 8 and r["price"] > 0
        assert r["price"] == r["price"].quantize(Decimal("0.01"))
    for r in res.tables["employees"].rows:
        assert 30000 <= r["salary"] <= 250000
    for r in res.tables["orders"].rows:
        assert r["status"] in {"pending", "paid", "shipped", "cancelled"}
        assert r["shipped_at"] is None or r["shipped_at"] >= r["placed_at"]
    for r in res.tables["order_items"].rows:
        assert 1 <= r["quantity"] <= 20


def test_same_seed_same_data_different_seed_differs(shop):
    _, a = gen(shop, seed=1)
    _, b = gen(shop, seed=1)
    _, c = gen(shop, seed=2)
    rows = lambda r: {n: t.rows for n, t in r.tables.items()}
    assert rows(a) == rows(b)
    assert rows(a) != rows(c)


def test_row_count_ratios(shop):
    plan = Plan(seed=1, tables={
        "customers": TablePlan(rows=10),
        "orders": TablePlan(ratio={"parent": "customers", "per_parent": 4}),
        "products": TablePlan(rows=5),
        "order_items": TablePlan(rows=30),
    })
    res = generate(shop, plan)
    assert len(res.tables["orders"].rows) == 40
    per_customer = {}
    for r in res.tables["orders"].rows:
        per_customer[r["customer_id"]] = per_customer.get(r["customer_id"], 0) + 1
    assert set(per_customer.values()) == {4}          # evenly spread


def test_self_reference_and_nullable_cycle_pass(shop):
    _, res = gen(shop)
    emps = res.tables["employees"].rows
    ids = {e["id"] for e in emps}
    assert emps[0]["manager_id"] is None
    assert all(e["manager_id"] in ids for e in emps if e["manager_id"] is not None)
    heads = [d["head_id"] for d in res.tables["departments"].rows if d["head_id"] is not None]
    assert heads and all(h in ids for h in heads)


def test_not_null_cycle_rows_are_complete(strict_cycle):
    res = generate(strict_cycle, Plan(seed=3, default_rows=6))
    a_ids = {r["id"] for r in res.tables["a"].rows}
    b_ids = {r["id"] for r in res.tables["b"].rows}
    assert all(r["b_id"] in b_ids for r in res.tables["a"].rows)
    assert all(r["a_id"] in a_ids for r in res.tables["b"].rows)


def test_column_rules_override_heuristics(shop):
    plan = default_plan(shop, seed=5, default_rows=10)
    plan.tables["customers"].columns = {
        "first_name": {"generator": "constant", "value": "Zed"},
        "age": {"generator": "int", "min": 30, "max": 31, "null_rate": 0},
        "phone": {"generator": "null"},
    }
    res = generate(shop, plan)
    rows = res.tables["customers"].rows
    assert {r["first_name"] for r in rows} == {"Zed"}
    assert {r["age"] for r in rows} <= {30, 31}
    assert all(r["phone"] is None for r in rows)


def test_skipped_parent_with_required_fk_is_an_error(shop):
    plan = default_plan(shop, default_rows=5)
    plan.tables["customers"].skip = True
    with pytest.raises(PlanError):
        generate(shop, plan)


def test_invalid_plan_is_rejected(shop):
    with pytest.raises(PlanError):
        generate(shop, Plan(tables={"nope": TablePlan(rows=1)}))
    with pytest.raises(PlanError):
        generate(shop, Plan(tables={"customers": TablePlan(columns={"age": {"generator": "bogus"}})}))


def test_unique_capacity_is_reported_not_violated(shop):
    plan = Plan(seed=1, tables={"customers": TablePlan(rows=5), "orders": TablePlan(rows=0),
                                "customer_profiles": TablePlan(rows=9), "order_items": TablePlan(rows=0)})
    plan.default_rows = 3
    res = generate(shop, plan)
    assert len(res.tables["customer_profiles"].rows) == 5      # 1:1 limited by parents
    assert any("customer_profiles" in w for w in res.warnings)
