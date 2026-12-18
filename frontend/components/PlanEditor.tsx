"use client";
import type { ColumnRule, Plan, Schema, TablePlan } from "@/lib/types";
import { GENERATORS } from "@/lib/types";

type Props = { schema: Schema; plan: Plan; order: string[]; onChange: (p: Plan) => void };

export default function PlanEditor({ schema, plan, order, onChange }: Props) {
  const setTable = (name: string, patch: Partial<TablePlan>) =>
    onChange({ ...plan, tables: { ...plan.tables, [name]: { ...plan.tables[name], ...patch } } });

  const setRule = (table: string, col: string, patch: ColumnRule | null) => {
    const cols = { ...(plan.tables[table]?.columns ?? {}) };
    if (patch === null) delete cols[col]; else cols[col] = { ...cols[col], ...patch };
    setTable(table, { columns: cols });
  };

  return (
    <div>
      {order.map((name) => {
        const t = schema.tables[name];
        const tp = plan.tables[name] ?? {};
        const parents = Array.from(new Set(t.foreign_keys.filter((f) => f.ref_table !== name).map((f) => f.ref_table)));
        const mode = tp.ratio ? "ratio" : "rows";
        return (
          <details className="table-card" key={name}>
            <summary>
              <strong>{name}</strong>
              {tp.skip && <span className="badge warn">skipped</span>}
              <span className="muted">{t.columns.length} cols · {t.foreign_keys.length} FK</span>
            </summary>
            <div className="body">
              <div className="row">
                <label>Row count by
                  <select value={mode} onChange={(e) =>
                    e.target.value === "ratio" && parents.length
                      ? setTable(name, { rows: undefined, ratio: { parent: parents[0], per_parent: 3 } })
                      : setTable(name, { ratio: null, rows: tp.rows ?? plan.default_rows })}>
                    <option value="rows">fixed rows</option>
                    <option value="ratio" disabled={!parents.length}>ratio to parent</option>
                  </select>
                </label>
                {mode === "rows" ? (
                  <label>Rows
                    <input type="number" min={0} value={tp.rows ?? plan.default_rows}
                      onChange={(e) => setTable(name, { rows: Math.max(0, Number(e.target.value) || 0) })} />
                  </label>
                ) : (
                  <>
                    <label>Parent
                      <select value={tp.ratio!.parent} onChange={(e) => setTable(name, { ratio: { ...tp.ratio!, parent: e.target.value } })}>
                        {parents.map((p) => <option key={p}>{p}</option>)}
                      </select>
                    </label>
                    <label>Per parent
                      <input type="number" min={0.1} step={0.5} value={tp.ratio!.per_parent}
                        onChange={(e) => setTable(name, { ratio: { ...tp.ratio!, per_parent: Number(e.target.value) || 1 } })} />
                    </label>
                  </>
                )}
                <label style={{ flex: "0 0 auto" }}>Skip
                  <input type="checkbox" checked={!!tp.skip} onChange={(e) => setTable(name, { skip: e.target.checked })} />
                </label>
              </div>
              <div className="muted" style={{ marginBottom: 4 }}>Column rules (blank generator = automatic)</div>
              {t.columns.filter((c) => !c.generated).map((c) => {
                const rule = tp.columns?.[c.name] ?? {};
                const g = rule.generator ?? "";
                return (
                  <div className="colrule" key={c.name}>
                    <span title={c.type}>{c.name} <span className="muted">{c.type}{c.nullable ? "" : " ·NN"}</span></span>
                    <select value={g} onChange={(e) => setRule(name, c.name, e.target.value ? { generator: e.target.value } : { generator: undefined })}>
                      {GENERATORS.map((x) => <option key={x} value={x}>{x || "auto"}</option>)}
                    </select>
                    <input type="number" min={0} max={1} step={0.05} placeholder="null%" title="null rate 0..1"
                      value={rule.null_rate ?? ""} disabled={!c.nullable}
                      onChange={(e) => setRule(name, c.name, { null_rate: e.target.value === "" ? undefined : Number(e.target.value) })} />
                    {g === "constant" && <input placeholder="value" value={rule.value ?? ""} onChange={(e) => setRule(name, c.name, { value: e.target.value })} />}
                    {g === "choice" && <input placeholder="a, b, c" value={(rule.values ?? []).join(", ")}
                      onChange={(e) => setRule(name, c.name, { values: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />}
                    {g === "template" && <input placeholder="user_{i}@example.com" value={rule.template ?? ""} onChange={(e) => setRule(name, c.name, { template: e.target.value })} />}
                    {(g === "int" || g === "float") && (
                      <span className="row" style={{ margin: 0 }}>
                        <input type="number" placeholder="min" value={rule.min ?? ""} onChange={(e) => setRule(name, c.name, { min: e.target.value === "" ? undefined : Number(e.target.value) })} />
                        <input type="number" placeholder="max" value={rule.max ?? ""} onChange={(e) => setRule(name, c.name, { max: e.target.value === "" ? undefined : Number(e.target.value) })} />
                      </span>
                    )}
                    {!["constant", "choice", "template", "int", "float"].includes(g) && <span />}
                  </div>
                );
              })}
            </div>
          </details>
        );
      })}
    </div>
  );
}
