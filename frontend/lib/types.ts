export type Column = { name: string; type: string; nullable: boolean; default?: string | null; identity?: string | null; generated?: boolean };
export type ForeignKey = { name: string; columns: string[]; ref_table: string; ref_columns: string[]; deferrable?: boolean };
export type Table = {
  name: string; columns: Column[]; primary_key: string[];
  uniques: { name: string; columns: string[] }[]; foreign_keys: ForeignKey[]; checks: { name: string; expr: string }[];
};
export type Schema = { name: string; tables: Record<string, Table>; enums: Record<string, string[]> };

export type ColumnRule = { generator?: string; null_rate?: number; value?: string; values?: string[]; min?: number; max?: number; template?: string };
export type TablePlan = {
  rows?: number; ratio?: { parent: string; per_parent: number } | null; skip?: boolean; columns?: Record<string, ColumnRule>;
};
export type Plan = { seed: number; default_rows: number; reference_date: string; mask_pii: boolean; tables: Record<string, TablePlan> };

export type TablePreview = { columns: string[]; requested: number; generated: number; pii_columns: string[]; rows: Record<string, unknown>[] };
export type Preview = {
  seed: number; order: string[]; total_rows: number; cycles: string[][]; skipped: string[]; warnings: string[];
  cuts: { table: string; fk: string; columns: string[]; parent: string; mode: string }[];
  tables: Record<string, TablePreview>;
};

export const GENERATORS = [
  "", "constant", "choice", "template", "sequence", "int", "float", "null", "first_name", "last_name", "full_name",
  "email", "username", "phone", "ssn", "city", "state", "country", "zip", "address", "company", "product", "word",
  "title", "sentence", "paragraph", "url", "ip", "uuid", "hex", "slug", "color",
];
