import type { Plan, Preview, Schema } from "./types";

async function call<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail ?? msg; } catch { /* keep status text */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return res.json() as Promise<T>;
}

export const api = {
  sampleSchema: () => call<Schema>("/sample-schema"),
  introspect: (dsn: string, schema: string) => call<Schema>("/introspect", { dsn: dsn || null, schema }),
  defaultPlan: (schema: Schema, seed: number, default_rows: number) => call<Plan>("/default-plan", { schema, seed, default_rows }),
  order: (schema: Schema) => call<{ order: string[]; cycles: string[][]; cuts: { table: string; parent: string; columns: string[]; mode: string }[] }>("/order", { schema }),
  preview: (schema: Schema, plan: Plan, sample: number, mask: boolean) => call<Preview>("/preview", { schema, plan, sample, mask }),
  async download(schema: Schema, plan: Plan, format: "sql" | "csv", mask: boolean) {
    const res = await fetch("/api/export", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ schema, plan, format, mask }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({ detail: res.statusText }))).detail);
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = format === "sql" ? "forge_seed.sql" : "forge_csv.zip";
    a.click();
    URL.revokeObjectURL(a.href);
  },
};
