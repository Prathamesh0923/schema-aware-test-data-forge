from forge.graph import plan_order
from forge.model import Column as C, ForeignKey as FK, Schema, Table as T


def test_topological_order_puts_parents_first(shop):
    order = plan_order(shop).order
    pos = {n: i for i, n in enumerate(order)}
    for t in shop.tables.values():
        for fk in t.foreign_keys:
            if fk.ref_table != t.name and not (t.name == "departments"):
                assert pos[fk.ref_table] < pos[t.name], (fk.ref_table, t.name)


def test_nullable_fk_is_the_cycle_breaker(shop):
    p = plan_order(shop)
    assert [sorted(c) for c in p.cycles] == [["departments", "employees"]]
    assert len(p.cuts) == 1
    cut = p.cuts[0]
    assert (cut.edge.child, cut.edge.fk.columns, cut.mode) == ("departments", ["head_id"], "nullable")
    assert p.order.index("departments") < p.order.index("employees")


def test_self_reference_is_not_a_cycle(shop):
    p = plan_order(shop)
    assert [e.child for e in p.self_refs] == ["employees"]


def test_not_null_cycle_falls_back_to_deferred(strict_cycle):
    p = plan_order(strict_cycle)
    assert len(p.cuts) == 1 and p.cuts[0].mode == "deferred"
    assert sorted(p.order) == ["a", "b"]


def test_three_table_cycle_is_broken_once():
    mk = lambda n, ref: T(n, [C("id", "integer", False), C("r", "integer", True)], ["id"], [],
                          [FK(f"{n}_r", ["r"], ref, ["id"])])
    s = Schema(tables={"x": mk("x", "y"), "y": mk("y", "z"), "z": mk("z", "x")})
    p = plan_order(s)
    assert len(p.cuts) == 1 and len(p.order) == 3


def test_ordering_is_deterministic(shop):
    assert plan_order(shop).order == plan_order(shop).order
