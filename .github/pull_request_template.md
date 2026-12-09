## What changes

<!-- One or two sentences. App code, migration, infrastructure, or pipeline? -->

## Why

<!-- Ticket, incident or request this answers. -->

## Release safety checklist

- [ ] All checks green, including **Release gate** (it is the required check)
- [ ] New migrations only **expand** (add nullable columns, tables, indexes); anything that drops or renames is a `_contract_` file for a later release
- [ ] The previous release still works on the new schema (the release test runs it against the migrated database)
- [ ] New SQL names its columns (no `SELECT *`)
- [ ] Settings that must differ per slot are added to the sticky list in `infra/main.tf`
- [ ] Dependencies changed? `requirements*.txt` regenerated with hashes from the `.in` files
- [ ] Docs updated (README, runbook, ADR if a design decision changed)
