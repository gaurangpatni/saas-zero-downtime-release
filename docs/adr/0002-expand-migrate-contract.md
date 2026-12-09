# 0002. Expand, migrate, contract for every schema change

- Status: accepted
- Date: 2026-12-05

## Context

Both slots talk to one PostgreSQL database (0001). During a release, and for as long as a rollback should stay possible, the old version (blue) and the new version (green) run against the same schema. Release 1.5.0 renames `workspaces.name` to `display_name`. Renaming the column in one step would break blue the moment the migration commits, and a rollback would land on a schema the old code cannot read.

## Decision

Split every incompatible change into three steps, each its own numbered SQL file in `app/migrations/`:

| Step | File | Released with | Effect |
|---|---|---|---|
| Expand | `0002_expand_add_display_name.sql` | 1.5.0 | add a nullable column; old code ignores it |
| Migrate | `0003_migrate_backfill_display_name.sql` | 1.5.0 | copy existing data into the new column |
| Contract | `0004_contract_drop_name.sql` | 1.6.0, after the rollback window | backfill again, `SET NOT NULL`, drop the old column |

Release 1.5.0 reads `COALESCE(display_name, name)` and writes both columns, so rows written by blue during the release are still shown, and rows written by green are still visible to blue after a rollback. The migration runner (`casewren/migrate.py`) skips any file with `_contract_` in its name unless it gets `--allow-contract`.

## Why

- Every state the database passes through during a release is valid for both running versions, so there is no moment when requests fail.
- Rollback needs no database rollback: swapping back to blue is enough, because the schema only grew.
- The rule is enforced in code, not only in a checklist: the runner holds contract files back, `/readyz` reports "not ready" when a column the version needs is missing, `tests/test_releases.py` checks that both versions' columns exist after each expand step, and the CI self-test runs `0004` too early on purpose and requires the release gate to fail.

## Consequences

- A rename takes two releases instead of one, and the code carries a fallback (`COALESCE`) for one release.
- SQL must name its columns. `SELECT *` would change shape when a column is added and can break prepared statements in the old version.
- Expand migrations set `lock_timeout`, so an `ALTER TABLE` that cannot get its lock quickly fails the release instead of blocking every request behind it.
- Backfills of large tables should run in batches; the sample table is small, so `0003` is a single statement.
