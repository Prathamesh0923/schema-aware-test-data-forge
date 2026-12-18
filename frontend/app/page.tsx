"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import PlanEditor from "@/components/PlanEditor";
import PreviewPane from "@/components/PreviewPane";
import { api } from "@/lib/api";
import type { Plan, Preview, Schema } from "@/lib/types";

export default function Home() {
  const [schema, setSchema] = useState<Schema | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [order, setOrder] = useState<string[]>([]);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [dsn, setDsn] = useState("");
  const [pgSchema, setPgSchema] = useState("public");
  const [sample, setSample] = useState(5);
  const fileRef = useRef<HTMLInputElement>(null);
  const planRef = useRef<HTMLInputElement>(null);

  const guard = async (fn: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  };

  const adopt = useCallback(async (s: Schema) => {
    const [p, o] = await Promise.all([api.defaultPlan(s, 42, 20), api.order(s)]);
    setSchema(s); setPlan(p); setOrder(o.order); setPreview(null);
  }, []);

  useEffect(() => { guard(async () => adopt(await api.sampleSchema())); }, [adopt]);

  const runPreview = () => guard(async () => { if (schema && plan) setPreview(await api.preview(schema, plan, sample, plan.mask_pii)); });
  const readFile = (f: File | undefined, cb: (t: string) => Promise<void> | void) =>
    f && guard(async () => { await cb(await f.text()); });

  return (
    <>
      <header><h1>Schema-Aware Test Data Forge</h1><span>reflect · plan · preview · export</span></header>
      <main>
        <section>
          <div className="card">
            <h2>1 · Schema</h2>
            <div className="row">
              <button className="secondary" disabled={busy} onClick={() => guard(async () => adopt(await api.sampleSchema()))}>Load sample</button>
              <button className="secondary" disabled={busy} onClick={() => fileRef.current?.click()}>Upload schema.json</button>
              <input ref={fileRef} type="file" accept=".json" hidden onChange={(e) => readFile(e.target.files?.[0], async (t) => adopt(JSON.parse(t)))} />
            </div>
            <div className="row">
              <label>Postgres DSN (blank = server's FORGE_DATABASE_URL)
                <input type="password" autoComplete="off" placeholder="postgresql://user:pass@host/db" value={dsn} onChange={(e) => setDsn(e.target.value)} />
              </label>
              <label style={{ flex: "0 0 90px" }}>Schema<input value={pgSchema} onChange={(e) => setPgSchema(e.target.value)} /></label>
              <button disabled={busy} onClick={() => guard(async () => adopt(await api.introspect(dsn, pgSchema)))}>Introspect</button>
            </div>
            <div className="muted">Reads catalogs only; no table data is read.</div>
          </div>

          {schema && plan && (
            <div className="card">
              <h2>2 · Plan</h2>
              <div className="row">
                <label>Seed<input type="number" value={plan.seed} onChange={(e) => setPlan({ ...plan, seed: Number(e.target.value) || 0 })} /></label>
                <label>Default rows<input type="number" min={0} value={plan.default_rows} onChange={(e) => setPlan({ ...plan, default_rows: Number(e.target.value) || 0 })} /></label>
                <label>Reference date<input type="date" value={plan.reference_date} onChange={(e) => setPlan({ ...plan, reference_date: e.target.value })} /></label>
              </div>
              <div className="row">
                <label style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                  <input type="checkbox" checked={plan.mask_pii} onChange={(e) => setPlan({ ...plan, mask_pii: e.target.checked })} /> Mask PII columns in preview/export
                </label>
                <button className="secondary" onClick={() => guard(async () => setPlan(await api.defaultPlan(schema, plan.seed, plan.default_rows)))}>Reset plan</button>
              </div>
              <div className="row">
                <button className="secondary" onClick={() => {
                  const a = document.createElement("a");
                  a.href = URL.createObjectURL(new Blob([JSON.stringify(plan, null, 2)], { type: "application/json" }));
                  a.download = "plan.json"; a.click(); URL.revokeObjectURL(a.href);
                }}>Save plan.json</button>
                <button className="secondary" onClick={() => planRef.current?.click()}>Load plan.json</button>
                <input ref={planRef} type="file" accept=".json" hidden onChange={(e) => readFile(e.target.files?.[0], (t) => setPlan(JSON.parse(t)))} />
              </div>
              <PlanEditor schema={schema} plan={plan} order={order} onChange={setPlan} />
            </div>
          )}
        </section>

        <section>
          <div className="card">
            <h2>3 · Preview &amp; export</h2>
            <div className="row">
              <label style={{ flex: "0 0 110px" }}>Sample rows<input type="number" min={1} max={100} value={sample} onChange={(e) => setSample(Number(e.target.value) || 5)} /></label>
              <button disabled={busy || !plan} onClick={runPreview}>Dry-run preview</button>
              <button className="secondary" disabled={busy || !plan} onClick={() => guard(() => api.download(schema!, plan!, "sql", plan!.mask_pii))}>Export SQL</button>
              <button className="secondary" disabled={busy || !plan} onClick={() => guard(() => api.download(schema!, plan!, "csv", plan!.mask_pii))}>Export CSV (zip)</button>
            </div>
            {error && <div className="error">{error}</div>}
            {preview ? <PreviewPane key={preview.seed + ":" + preview.total_rows} preview={preview} /> :
              <div className="muted">Run a dry-run to inspect insert order, cycle handling and sample rows. Nothing is written anywhere.</div>}
          </div>
        </section>
      </main>
    </>
  );
}
