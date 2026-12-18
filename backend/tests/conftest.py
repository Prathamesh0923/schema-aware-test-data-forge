import pytest

from forge.model import Column as C, ForeignKey as FK, Schema, Table as T
from forge.samples import shop_schema


@pytest.fixture
def shop():
    return shop_schema()


@pytest.fixture
def strict_cycle():
    """a.b_id -> b and b.a_id -> a, both NOT NULL (needs deferred constraints)."""
    return Schema(tables={
        "a": T("a", [C("id", "integer", False), C("b_id", "integer", False)], ["id"], [],
               [FK("a_b", ["b_id"], "b", ["id"], deferrable=True)]),
        "b": T("b", [C("id", "integer", False), C("a_id", "integer", False)], ["id"], [],
               [FK("b_a", ["a_id"], "a", ["id"], deferrable=True)]),
    })
