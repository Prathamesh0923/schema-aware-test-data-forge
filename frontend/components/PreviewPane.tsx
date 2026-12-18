"use client";
import { useState } from "react";
import type { Preview } from "@/lib/types";

export default function PreviewPane({ preview }: { preview: Preview }) {
  const [active, setActive] = useState<string>(preview.order[0]);
  const tab = preview.tables[active] ?? preview.tables[preview.order[0]];
  const name = preview.tables[active] ? active : preview.order[0];
  return (
    <div>
      <div className="muted">seed {preview.seed} · {preview.total_rows} rows total · insert order:</div>
      <div className="order" style={{ margin: "6px 0 10px" }}>
        {preview.order.map((t, i) => (
          <span key={t} className="order">{i > 0 && <span className="arrow">→</span>}<span className="badge">{t}</span></span>
        ))}
      </div>
      {preview.cuts.map((c) => (
        <div key={c.table + c.fk} className="muted">
          cycle break: <b>{c.table}.{c.columns.join(",")}</b> → {c.parent} ({c.mode === "nullable" ? "NULL on insert, UPDATE in 2nd pass" : "DEFERRED constraint"})
        </div>
      ))}
      {preview.warnings.filter((w) => !w.startsWith("cycle")).map((w) => <div className="warnings" key={w}>⚠ {w}</div>)}
      <div className="tabs" style={{ marginTop: 10 }}>
        {preview.order.map((t) => (
          <button key={t} className={t === name ? "on" : ""} onClick={() => setActive(t)}>
            {t} <span className="muted" style={{ color: "inherit", opacity: 0.7 }}>{preview.tables[t].generated}</span>
          </button>
        ))}
      </div>
      {tab && (
        <div className="scroll">
          <table>
            <thead><tr>{tab.columns.map((c) => <th key={c}>{c}{tab.pii_columns.includes(c) ? " 🔒" : ""}</th>)}</tr></thead>
            <tbody>
              {tab.rows.map((r, i) => (
                <tr key={i}>
                  {tab.columns.map((c) => {
                    const v = r[c];
                    return v === null || v === undefined
                      ? <td key={c} className="null">NULL</td>
                      : <td key={c} title={String(v)}>{typeof v === "object" ? JSON.stringify(v) : String(v)}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {tab && tab.generated < tab.requested && <div className="warnings">only {tab.generated} of {tab.requested} rows could be generated</div>}
    </div>
  );
}
