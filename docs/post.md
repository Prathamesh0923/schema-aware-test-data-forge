Seeding a Postgres schema with foreign-key cycles is where most fake-data scripts quietly break.

I built Schema-Aware Test Data Forge to generate seed data from a schema's catalogs (pg_class, pg_constraint, pg_enum), without reading table data. It builds the FK graph, orders tables, and generates rows that satisfy NOT NULL, UNIQUE, enums, varchar lengths, numeric precision and parsed CHECK constraints. CHECKs it can't parse show up as warnings instead of being skipped.

The part I found most interesting is cycles. Self-references are handled directly. For multi-table cycles, the code finds strongly connected components and repeatedly cuts one FK in each cycle. It prefers a nullable FK: insert NULL first, then run a second-pass UPDATE. If every FK in the cycle is NOT NULL, it falls back to a deferred constraint (SET CONSTRAINTS ALL DEFERRED), which needs DEFERRABLE FKs. The rest is topological order, alphabetical among ready tables, so the result is deterministic.

Each table gets its own RNG from the seed plus its name, so the same inputs give identical output. Emails use example.com and phones use 555-01xx.

It has a FastAPI backend, a Next.js UI, SQL/CSV export and 33 database-free pytest tests.

#PostgreSQL #TestData #Python #FastAPI #BackendEngineering
