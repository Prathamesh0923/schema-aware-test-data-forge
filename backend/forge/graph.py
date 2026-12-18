"""Foreign-key dependency graph, topological order and cycle breaking."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .model import ForeignKey, Schema


@dataclass(frozen=True)
class Edge:
    child: str
    parent: str
    fk: ForeignKey

    def nullable(self, schema: Schema) -> bool:
        t = schema.tables[self.child]
        return all(t.column(c).nullable for c in self.fk.columns)


@dataclass
class Cut:
    """A foreign key filled in after the parent table exists (cycle breaker)."""
    edge: Edge
    mode: str          # "nullable": insert NULL then UPDATE | "deferred": deferred constraint


@dataclass
class OrderPlan:
    order: list[str]
    cuts: list[Cut] = field(default_factory=list)
    cycles: list[list[str]] = field(default_factory=list)       # strongly connected components (size>1)
    self_refs: list[Edge] = field(default_factory=list)


def build_edges(schema: Schema, tables: Iterable[str] | None = None) -> list[Edge]:
    names = set(tables if tables is not None else schema.tables)
    edges = []
    for tname in sorted(names):
        for fk in schema.tables[tname].foreign_keys:
            if fk.ref_table in names:
                edges.append(Edge(tname, fk.ref_table, fk))
    return edges


def _sccs(nodes: list[str], adj: dict[str, set[str]]) -> list[list[str]]:
    index, low, on, stack, out = {}, {}, set(), [], []
    counter = [0]

    def strong(v: str) -> None:
        index[v] = low[v] = counter[0]; counter[0] += 1
        stack.append(v); on.add(v)
        for w in sorted(adj.get(v, ())):
            if w not in index:
                strong(w); low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop(); on.discard(w); comp.append(w)
                if w == v:
                    break
            out.append(sorted(comp))

    for n in nodes:
        if n not in index:
            strong(n)
    return out


def _find_cycle(edges: list[Edge]) -> list[Edge] | None:
    out: dict[str, list[Edge]] = {}
    for e in edges:
        out.setdefault(e.child, []).append(e)
    color: dict[str, int] = {}
    path: list[Edge] = []

    def dfs(v: str) -> list[Edge] | None:
        color[v] = 1
        for e in sorted(out.get(v, []), key=lambda x: (x.parent, x.fk.name)):
            if color.get(e.parent, 0) == 1:
                # collect from where the cycle starts
                start = next(i for i, pe in enumerate(path) if pe.child == e.parent) if any(
                    pe.child == e.parent for pe in path) else len(path)
                return path[start:] + [e]
            if color.get(e.parent, 0) == 0:
                path.append(e)
                r = dfs(e.parent)
                if r:
                    return r
                path.pop()
        color[v] = 2
        return None

    for n in sorted(out):
        if color.get(n, 0) == 0:
            path.clear()
            r = dfs(n)
            if r:
                return r
    return None


def plan_order(schema: Schema, tables: Iterable[str] | None = None) -> OrderPlan:
    names = sorted(tables if tables is not None else schema.tables)
    edges = build_edges(schema, names)
    self_refs = [e for e in edges if e.child == e.parent]
    live = [e for e in edges if e.child != e.parent]

    adj: dict[str, set[str]] = {n: set() for n in names}
    for e in live:
        adj[e.child].add(e.parent)
    cycles = [c for c in _sccs(names, adj) if len(c) > 1]

    cuts: list[Cut] = []
    while True:
        cyc = _find_cycle(live)
        if not cyc:
            break

        def score(e: Edge):
            can_null = e.nullable(schema) and bool(schema.tables[e.child].primary_key)
            return (0 if can_null else 1, 0 if e.fk.deferrable else 1, e.child, e.fk.name)

        pick = min(cyc, key=score)
        mode = "nullable" if (pick.nullable(schema) and schema.tables[pick.child].primary_key) else "deferred"
        cuts.append(Cut(pick, mode))
        live = [e for e in live if e != pick]

    # Kahn's algorithm, deterministic (alphabetical among ready tables)
    deps = {n: set() for n in names}
    for e in live:
        deps[e.child].add(e.parent)
    order: list[str] = []
    ready = sorted(n for n in names if not deps[n])
    while ready:
        n = ready.pop(0)
        order.append(n)
        for m in names:
            if n in deps[m]:
                deps[m].discard(n)
                if not deps[m] and m not in order and m not in ready:
                    ready.append(m)
        ready.sort()
    if len(order) != len(names):  # pragma: no cover - defensive
        raise RuntimeError("could not order tables; unresolved cycle")
    return OrderPlan(order=order, cuts=cuts, cycles=cycles, self_refs=self_refs)
