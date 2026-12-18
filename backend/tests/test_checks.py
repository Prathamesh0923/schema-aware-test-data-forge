from decimal import Decimal

from forge.checks import parse_checks


def test_range_and_strict_bounds():
    r = parse_checks(["CHECK (((age >= 18) AND (age <= 120)))", "CHECK ((price > (0)::numeric))"])
    assert (r.columns["age"].lo, r.columns["age"].hi) == (Decimal(18), Decimal(120))
    assert r.columns["price"].lo_strict and r.columns["price"].lo == 0


def test_allowed_values_from_any_array():
    r = parse_checks(["CHECK (((status)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[])))"])
    assert r.columns["status"].allowed == ["a", "b"]


def test_length_and_nonempty():
    r = parse_checks(["CHECK ((char_length((name)::text) >= 2))", "CHECK (((nick)::text <> ''::text))"])
    assert r.columns["name"].min_len == 2 and r.columns["nick"].min_len == 1


def test_column_comparison_and_null_escape():
    r = parse_checks(["CHECK (((shipped IS NULL) OR (shipped >= placed)))", "CHECK ((end_d >= start_d))"])
    assert [(c.left, c.op, c.right) for c in r.comparisons] == [("shipped", ">=", "placed"), ("end_d", ">=", "start_d")]


def test_unknown_checks_are_reported_not_ignored():
    r = parse_checks(["CHECK ((code ~ '^[A-Z]+$'::text))"])
    assert len(r.unparsed) == 1
