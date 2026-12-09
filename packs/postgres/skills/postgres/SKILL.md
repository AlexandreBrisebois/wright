---
name: postgres
description: Change or review PostgreSQL schema, migrations, queries, indexes and concurrency - expand/migrate/contract, lock-aware DDL with timeouts, CONCURRENTLY indexes outside transactions, constraints as the last line of defense, isolation and row locks, idempotent writes, bound parameters, keyset pagination, and tests against a real Postgres. Use whenever storage, SQL, an ORM mapping or a migration is in scope. Application code rules stay in the language pack.
---

# PostgreSQL

Find the real versions first: the server (compose image, managed service), the
driver or ORM (lockfile) and the migration tool. An image tag declares intent; it
doesn't prove what runs. Read the manual for that major before relying on lock
behavior or a newer feature.

## Never lose data by accident

- Resetting, dropping, truncating, removing volumes, reseeding or restoring needs
  explicit authorization that names the data and the environment. Routine schema
  work never implies it, and a failed migration never falls back to a reset:
  report the failure and stop.
- Never overwrite the approved schema to match incidental drift in a live
  database; surface the drift.

## Evolve schema in three steps

**Expand → migrate → contract**, each deployable on its own, so old and new code
can run at the same time:

1. **Expand:** add the new column, table or index (nullable or with a default),
   and write to both shapes if needed.
2. **Migrate:** backfill in batches (bounded `UPDATE ... WHERE id BETWEEN`),
   then switch reads.
3. **Contract:** drop the old shape in a later release, after nothing reads it.

Renaming a column in place, or adding a `NOT NULL` column to a big table in one
step, breaks the code that is still running.

## Lock-aware migrations

- Start migrations with `SET lock_timeout = '5s'` (and a `statement_timeout`)
  so a blocked DDL statement fails fast instead of queueing every query behind
  it. Retry rather than wait.
- **Indexes on existing tables:** `CREATE INDEX CONCURRENTLY`, outside a
  transaction block. If it fails, it leaves an `INVALID` index: drop it and
  retry (`pg_index.indisvalid`). The `pg-index-not-concurrent` ratchet freezes
  existing non-concurrent index creation in migrations.
- **`NOT NULL` on a large table:** add `CHECK (col IS NOT NULL) NOT VALID`,
  `VALIDATE CONSTRAINT` (doesn't block writes), then set `NOT NULL` (fast with the
  validated check), then drop the check. Foreign keys the same way:
  `NOT VALID` then `VALIDATE`.
- Know which statements rewrite the table (changing a column type usually does)
  and schedule them as a copy-and-swap instead.
- Review the whole migration sequence: which steps run inside a transaction,
  which can't, and what happens if it stops halfway. Make it safe to re-run.

## The database enforces the invariants

- `NOT NULL`, `CHECK`, `UNIQUE`, foreign keys and exclusion constraints are the
  last line of defense against every code path, including the ones written by
  other agents in parallel. Validation in application code is in addition to
  them, not instead of them.
- Types: `timestamptz` for instants (never `timestamp` without time zone,
  `pg-timestamp-without-tz` ratchet), `numeric` for money, `text` with a `CHECK`
  instead of `varchar(n)`, `bigint` identity or UUID (v7 if ordering matters) keys,
  `jsonb` only for genuinely schemaless data.
- Storage is its own model: API DTOs don't have to mirror tables. Map
  explicitly.

## Concurrency and idempotency

- Know the isolation level you rely on (default `READ COMMITTED`). For
  read-modify-write, use `SELECT ... FOR UPDATE`, an atomic `UPDATE ... SET x = x + 1`,
  or optimistic concurrency with a version column checked in the `WHERE`.
- Work queues: `FOR UPDATE SKIP LOCKED`.
- Retried writes are idempotent: an idempotency key with a `UNIQUE` constraint
  and `INSERT ... ON CONFLICT`. Under `SERIALIZABLE`, retry on serialization
  failures (SQLSTATE `40001`).
- One write path per aggregate: two code paths updating the same rows is a race
  that shows up only under load.

## Queries

- **Always bind parameters.** Never build SQL by string interpolation or
  concatenation, including in "internal" tools (`sql-interpolated-query`
  ratchet).
- Indexes match the query's filter and sort (multi-column order matters; partial
  indexes for hot subsets). Check the plan with `EXPLAIN`; remember `EXPLAIN
  ANALYZE` executes the query, so run it only on an isolated copy for writes.
  An index declaration doesn't prove the planner uses it.
- Paginate large lists with keyset pagination (`WHERE (created_at, id) < ($1, $2)
  ORDER BY created_at DESC, id DESC LIMIT n`), not a growing `OFFSET`.
- Avoid N+1 queries from ORMs: load related rows in one query.

## Tests

- **Test against a real Postgres** (Testcontainers or a disposable instance) for
  anything that depends on constraints, transactions, locking, SQL, JSONB or
  extensions. In-memory providers and SQLite can't prove PostgreSQL behavior.
- Assert persisted rows and constraint violations, not just API responses.
- Run the migration on an empty database **and** on a copy with existing data
  when the change touches populated tables.
- If no database is available, report those checks as blocked. Reading a
  migration or a static model test is not a passing run.

## Review checklist

- [ ] No reset or destructive step without explicit authorization.
- [ ] Expand/migrate/contract; old code still works mid-deploy.
- [ ] lock_timeout set; indexes CONCURRENTLY; NOT NULL and FKs via NOT VALID + VALIDATE.
- [ ] Invariants enforced by constraints; timestamptz; numeric money.
- [ ] Concurrent writes locked, versioned or idempotent.
- [ ] Parameters bound; plan checked; keyset pagination.
- [ ] Tested against real Postgres, on empty and populated data.
