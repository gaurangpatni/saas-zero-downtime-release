# 0003. Sticky slot settings only for values that describe the slot

- Status: accepted
- Date: 2026-12-05

## Context

A slot swap moves the code and, by default, every app setting with it. Some values must stay with the slot instead: the production slot must keep saying it is production after a swap. App Service calls these slot settings ("sticky"). Marking too much as sticky has the opposite risk: during swap with preview App Service applies the target slot's sticky settings to the source slot, so anything sticky is tested only in phase 1 of the swap, not before.

## Decision

Only two settings are sticky (`sticky_settings` in `infra/modules/app-service/main.tf`):

| Setting | production slot | staging slot |
|---|---|---|
| `SLOT_NAME` | `production` | `staging` |
| `PUBLIC_BASE_URL` | `https://<app>.azurewebsites.net` | `https://<app>-staging.azurewebsites.net` |

Everything else, including `DATABASE_URL` (a Key Vault reference), is shared and identical on both slots. The app shows the slot in its header and returns it in the `X-App-Slot` header, so a smoke test can see which settings an instance runs with.

## Why

- `DATABASE_URL` must not be sticky: both slots use the same database during a release (0002). A per-slot database would make the swap move customers to different data.
- Slot identity is the one thing that genuinely differs. Keeping it sticky lets the pipeline prove that swap with preview worked: after phase 1 the staging URL reports `X-App-Slot: production` (`--expect-slot production` in `templates/stages-swap.yml`).
- Few sticky values means fewer surprises: what was tested in staging is what runs in production.

## Consequences

- A new setting is shared by default. Making it sticky is a deliberate change in Terraform, reviewed with the pull request checklist.
- Changing a sticky setting restarts that slot; changing a shared setting restarts both. Plan setting changes outside release windows.
- `terraform test` checks that `DATABASE_URL` is not sticky and that both slots get their own `SLOT_NAME`.
