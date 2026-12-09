# SaaS Zero-Downtime Release

Releases of a subscription web app that customers never notice: the new version goes live through a staging slot and a traffic switch, and a bad release is undone by switching back.

[![ci](https://github.com/gaurangpatni/saas-zero-downtime-release/actions/workflows/ci.yml/badge.svg)](https://github.com/gaurangpatni/saas-zero-downtime-release/actions/workflows/ci.yml)
![License: MIT](https://img.shields.io/badge/License-MIT-blue)

> Designed for Azure; release pattern proven in CI with a local stand-in for the slot swap; Azure deployment runbook included. Portfolio project with a demo app; not used in production.

## Business case

**Scenario:** a US legal-services company sells Casewren, a subscription workspace where law-firm teams manage their workspaces, seats and plans. It runs on one web server and one PostgreSQL database. Every release happens in a night-time maintenance window: a maintenance page goes up, the app is stopped, the database is migrated in place, and the new version is started and checked by hand.

**The problem.** Every release of a subscription product takes the site down for paying customers, and rolling back is slow and risky.

**Why it costs the business**

- **Paying customers locked out.** Firms that work late or in other time zones get a 503 page and lose unsaved work, during a service they pay for every month.
- **Releases get batched.** Because each release means downtime and a late night, changes pile up, so every release is bigger and more likely to break something.
- **Rollback means restoring a backup.** The migration changed the schema in place, so going back means restoring the database and redeploying the old build, with the site still down.
- **Night work and support load.** Engineers release at night; support answers the questions from customers who hit the maintenance page.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/current-state-dark.svg">
  <img src="docs/images/current-state-light.svg" alt="Current state: the Casewren dashboard is replaced by a 503 maintenance page during a release, the number of signed-in customers drops to zero for the maintenance window and only partly recovers, release steps are maintenance page on, stop the app, back up and migrate, start the new version, page off, and rollback means restoring a database backup." width="100%">
</picture>

## Solution

The new version is started next to the old one, checked, and then receives the traffic. Nothing customers use is stopped.

- **Two slots, one switch.** Azure App Service runs the production slot (blue, current release) and a staging slot (green, new release) on one plan. A slot swap moves the traffic; swapping again moves it back.
- **Database changes that both versions survive.** Schema changes are split into expand, migrate and contract. A release only adds (column `display_name`, backfill); the old column is dropped one release later. Old and new code run on the same database during the release, so a rollback needs no database restore.
- **Checked before customers see it.** Green must answer `/readyz` (database reachable, every column it needs present), pass a smoke test on its own URL, and pass it again during *swap with preview*, when it already runs with production's settings. Then an approval on the production environment completes the swap.
- **Rollback is a swap back.** If anything fails after the swap started, the pipeline cancels the preview or swaps back. The previous version is still running and warm in the other slot.
- **Proven on every pull request.** CI packages both versions, runs them behind nginx with PostgreSQL 17, and switches traffic and switches it back while k6 sends 40 requests per second. The gate requires 0 failed requests and p95 below 500 ms; a self-test proves the gate blocks two kinds of broken release.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/solution-dark.svg">
  <img src="docs/images/solution-light.svg" alt="Solution: customers reach the production URL; blue release 1.4.0 serves them while green release 1.5.0 is deployed to the staging slot, both on one PostgreSQL database with the expand migration applied. Traffic moves to green after the preview check and approval, and back to blue on rollback. Release steps: deploy to staging, expand migration, warm up and smoke test, swap with preview, approve and complete, swap back if needed." width="100%">
</picture>

## Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.svg">
  <img src="docs/images/architecture-light.svg" alt="Architecture: an Azure DevOps pipeline with a workload identity federation service connection deploys the zip package to the staging slot, migrates PostgreSQL through a temporary firewall rule, swaps with preview after an approval and swaps back on failure. One Linux App Service plan holds the production and staging slots with sticky SLOT_NAME and PUBLIC_BASE_URL settings, a user-assigned managed identity resolves the Key Vault reference for the database URL, both slots share a PostgreSQL flexible server, logs go to Log Analytics and Application Insights probes /readyz on both slots. Below, the GitHub Actions stand-in: k6, nginx live and preview listeners, blue and green gunicorn processes and PostgreSQL 17." width="100%">
</picture>

| Part | What it is | Code |
|---|---|---|
| App | Casewren, Flask + Gunicorn + psycopg 3: workspace dashboard, plans and workspace pages, JSON API, `/healthz` (liveness, no database) and `/readyz` (database and required columns); version and slot in every page and in `X-App-Version` / `X-App-Slot` headers | [`app/casewren/`](app/casewren/) |
| Releases | Release table: what 1.4.0 and 1.5.0 read, write and require from the schema | [`releases.py`](app/casewren/releases.py) |
| Migrations | Plain versioned SQL, expand / migrate / contract; runner with advisory lock that holds contract files back | [`app/migrations/`](app/migrations/), [`migrate.py`](app/casewren/migrate.py) |
| Package | One zip per release: app code, migrations, `gunicorn.conf.py`, hash-locked `requirements.txt` and a `VERSION` file; checked before use. CI tests the zips, App Service runs the same kind of zip (Python 3.13 code deploy, no containers) | [`package-app.sh`](scripts/package-app.sh), [`gunicorn.conf.py`](app/gunicorn.conf.py) |
| Release test | Blue/green switch and switch back under k6 load, behind nginx; report and gate | [`release-test.sh`](scripts/release-test.sh), [`release/`](release/), [`release_report.py`](scripts/release_report.py) |
| Azure target | App Service plan + web app + `staging` slot, sticky settings, health check, swap warm-up; PostgreSQL flexible server; Key Vault reference; Application Insights + Log Analytics; managed identity; Python 3.13 runtime and start command. Validated, not deployed | [`infra/`](infra/) |
| Release pipeline | Azure Pipelines: build, deploy to slot, expand migration, smoke test, swap with preview, approval, complete swap, verify, cancel or swap back. Checked, not run | [`pipelines/azure-devops/`](pipelines/azure-devops/) |

## Tech stack

| Area | Tools |
|---|---|
| App | Python 3.13, Flask 3.1, Gunicorn 27, psycopg 3.3 with psycopg-pool, pytest 9, Ruff; dependencies locked with hashes (`uv pip compile --generate-hashes`) |
| Database | PostgreSQL 17 (in CI from apt.postgresql.org, on Azure the flexible server), plain SQL migrations |
| Packaging | Zip deploy to App Service (Python 3.13, Oryx installs `requirements.txt`); no Docker, no registry |
| Release test | nginx (Ubuntu package) as the traffic switch, gunicorn processes as blue and green, k6 2.4.0 as customer traffic |
| Infrastructure as code | Terraform 1.17.3 (`>= 1.11` for write-only arguments), `hashicorp/azurerm ~> 4.81`, `terraform test` with `mock_provider`, TFLint 0.66.0 + azurerm ruleset 0.33.0, Checkov 3.4.14 |
| CI | GitHub Actions; actionlint 1.7.12, ShellCheck 0.11.0 |
| CD (Azure) | Azure Pipelines: `AzureWebApp@1` (zip to the staging slot), `PublishPipelineArtifact@1`, `AzureAppServiceManage@0` (Start Swap With Preview, Complete Swap, Cancel Swap, Swap Slots), `AzureKeyVault@2`, `AzureCLI@2`, environments with approvals, workload identity federation |
| Cloud | Azure App Service (Linux, deployment slots), Azure Database for PostgreSQL, Key Vault, Application Insights, Log Analytics, managed identity |
| Docs | Architecture decision records, runbook, animated SVG diagrams generated by Python |

## Features demonstrated

- **Zero-downtime switch and switch back under load, measured.** [`release-test.sh`](scripts/release-test.sh) runs blue and green from their zip packages, as gunicorn processes behind nginx, and switches by rewriting the upstream and reloading nginx (old workers finish in-flight requests). k6 ([`k6-release.js`](release/k6-release.js)) sends reads and writes at a constant 40 requests/s through every phase. [`release_report.py`](scripts/release_report.py) fails the job unless failed requests = 0, p95 < 500 ms, every check passed and both versions served traffic, and writes a per-phase table to the job summary.
- **Deterministic, no sleeps as hope.** Every wait is a condition with a deadline (`/readyz` answers, five fresh requests in a row come from the new version, k6 has completed N more requests); each phase is held for the same number of requests.
- **Expand, migrate, contract.** [`0002`](app/migrations/0002_expand_add_display_name.sql) adds a nullable column with a `lock_timeout`, [`0003`](app/migrations/0003_migrate_backfill_display_name.sql) backfills, [`0004`](app/migrations/0004_contract_drop_name.sql) is held back by the runner unless `--allow-contract`. Release 1.5.0 reads `COALESCE(display_name, name)` and writes both columns ([`store.py`](app/casewren/store.py)); no `SELECT *`.
- **Gates that block, proven.** [`release-self-test.sh`](scripts/release-self-test.sh) runs a contract migration too early (must fail on customer errors) and a release without its migration (must stop before the switch with 0 failed requests).
- **Readiness that knows the schema.** `/readyz` checks the database and every column the running version uses; App Service uses it as the swap warm-up path (`WEBSITE_SWAP_WARMUP_PING_PATH`), CI and the pipeline use it before any switch.
- **Both versions tested against a real database.** [`test_postgres.py`](app/tests/test_postgres.py) runs 1.4.0 and 1.5.0 on one PostgreSQL 17 schema: blue's writes are visible to green and the other way round; contract too early breaks both. [`test_releases.py`](app/tests/test_releases.py) checks the release table against the migration files.
- **Slots, sticky settings and swap warm-up in Terraform, unit-tested.** [`app_service.tftest.hcl`](infra/modules/app-service/tests/app_service.tftest.hcl) asserts that `SLOT_NAME` and `PUBLIC_BASE_URL` are sticky, `DATABASE_URL` is shared, the warm-up path is `/readyz`, both slots run the same Python 3.13 start command, and Basic plans (no slots) are rejected; 17 `terraform test` runs across three modules, no Azure login.
- **Secret never in state.** The PostgreSQL password is an `ephemeral "random_password"` written with `administrator_password_wo` and `value_wo` into Key Vault; App Service reads it through a Key Vault reference with a user-assigned identity ([`infra/main.tf`](infra/main.tf)).
- **Swap with preview, approval, rollback in the pipeline.** [`stages-swap.yml`](pipelines/azure-devops/templates/stages-swap.yml) and [`stages-rollback.yml`](pipelines/azure-devops/templates/stages-rollback.yml); the smoke test checks `X-App-Slot: production` on the staging URL to prove phase 1 applied production's settings. [`check_pipelines.py`](scripts/check_pipelines.py) checks every template reference, parameter and task input against the task reference.
- **Supply chain hygiene.** Every downloaded tool is checked against a SHA-256 in [`install-tools.sh`](scripts/install-tools.sh); Python packages install with `--require-hashes`; PostgreSQL comes from its signed apt repository; `permissions: contents: read`; no secrets anywhere.

## CI/CD pipeline

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/pipeline-dark.svg">
  <img src="docs/images/pipeline-light.svg" alt="Pipeline: pull_request, push to main and workflow_dispatch start lint, unit-tests and infra in parallel; package follows unit-tests; release-test and release-self-test follow package; release-gate needs all six jobs. Inside release-test: blue live, expand migration, green ready, preview check, switch, switch back, with requests served by blue, then green, then blue again. Below, the Azure Pipelines stages, which this repository checks but does not run." width="100%">
</picture>

**GitHub Actions** ([`ci.yml`](.github/workflows/ci.yml), runs here on every pull request and on `main`):

| Job | What it does | Why it matters | File |
|---|---|---|---|
| Lint | Ruff, ShellCheck on every script, actionlint on the workflow | Broken scripts fail here, not halfway through a release | [`lint.sh`](scripts/lint.sh) |
| Unit + integration tests | pytest for both releases; migrations and both releases against PostgreSQL 17 | Proves old and new code work on the same schema | [`unit-tests.sh`](scripts/unit-tests.sh) |
| Package | `casewren-1.4.0.zip` and `casewren-1.5.0.zip`, contents and reported version checked, saved as one artifact | The release jobs test exactly these zips | [`package-app.sh`](scripts/package-app.sh) |
| Zero-downtime release test | Blue live, expand migration, green ready, preview check, switch, switch back, under 40 req/s | The release pattern itself is tested, with numbers in the job summary | [`release-test.sh`](scripts/release-test.sh) |
| Release gate self-test | Contract too early and missing migration must both be blocked | A gate that silently stopped working turns CI red | [`release-self-test.sh`](scripts/release-self-test.sh) |
| Infrastructure | `terraform fmt`, `validate`, `test` (mocked azurerm); TFLint; Checkov (Terraform, workflow, pipeline entry file); Azure Pipelines template check | Azure code is checked without an Azure account | [`gate-iac.sh`](scripts/gate-iac.sh) |
| Release gate | Needs all six jobs; PASS/BLOCKED table | The one required check for `main` | [`quality_gate.py`](scripts/quality_gate.py) |

**Azure release pipeline** ([`azure-pipelines.yml`](pipelines/azure-devops/azure-pipelines.yml); **not run by this repository's CI**, checked by it):

| Stage | What it does | File |
|---|---|---|
| Build | pytest, `package-app.sh <version>`, publish `casewren-<version>.zip` as the pipeline artifact `package` | [`stages-build.yml`](pipelines/azure-devops/templates/stages-build.yml) |
| DeployStaging | `AzureWebApp@1` deploys the zip to slot `staging` (environment `casewren-staging`); production untouched | [`stages-staging.yml`](pipelines/azure-devops/templates/stages-staging.yml) |
| MigrateExpand | `AzureKeyVault@2` reads `database-url`; temporary firewall rule for the agent IP; `migrate up` from the release package; rule removed even on failure | [`steps-migrate.yml`](pipelines/azure-devops/templates/steps-migrate.yml) |
| SmokeStaging | Read-only smoke test on the staging URL: version, slot `staging`, pages, API contract | [`steps-smoke.yml`](pipelines/azure-devops/templates/steps-smoke.yml) |
| SwapWithPreview | `AzureAppServiceManage@0` `Start Swap With Preview`; smoke test again, now expecting slot `production` | [`stages-swap.yml`](pipelines/azure-devops/templates/stages-swap.yml) |
| CompleteSwap | Deployment job on environment `casewren-production` (approval check), then `Complete Swap` | [`stages-swap.yml`](pipelines/azure-devops/templates/stages-swap.yml) |
| VerifyProduction | Smoke test on the production URL | [`stages-swap.yml`](pipelines/azure-devops/templates/stages-swap.yml) |
| CancelSwap | Swap started but not completed (failed check or rejected approval): `Cancel Swap` | [`stages-rollback.yml`](pipelines/azure-devops/templates/stages-rollback.yml) |
| SwapBack | Swap completed but verification failed, or run with `action: swap-back`: `Swap Slots` back, no approval | [`stages-rollback.yml`](pipelines/azure-devops/templates/stages-rollback.yml) |

Workflow defaults: `permissions: contents: read`, no secrets, PR runs cancelled by a newer push, runs on `main` never cancelled, action major versions and tool versions pinned. Reports and the k6 results are uploaded as `reports-*` artifacts, also when a job fails.

<details>
<summary><strong>Considerations</strong> (by Well-Architected pillar)</summary>

### Reliability

- No step of a release stops the version customers use; rollback is a swap to a version that is still running.
- Schema changes are backward compatible for one release, so both slots and a rollback work on the same database.
- `/healthz` (liveness) never touches the database, so a database problem does not make App Service replace healthy instances; `/readyz` gates swaps and switches.
- Swap warm-up waits for `/readyz` on every instance; availability tests probe `/readyz` on both slots; an alert fires on production 5xx.
- Prod settings in `prod.tfvars.example`: 3 zone-balanced instances, zone-redundant PostgreSQL standby, geo-redundant backups, 35-day point-in-time restore.

### Security

- CI holds no secrets and no cloud credentials; the workflow token can only read the repository.
- The Azure Pipelines service connection uses workload identity federation (no client secret) scoped to the resource group, plus two data-plane roles.
- The database password never appears in Terraform state or plan files (ephemeral resource, write-only arguments); App Service reads it through a Key Vault reference.
- Both slots: HTTPS only, TLS 1.3, FTP and basic publishing credentials off, Key Vault references through a managed identity.
- No container registry or image to secure: App Service runs a patched Python 3.13 platform image that Microsoft maintains. Pages send a strict Content-Security-Policy.

### Cost optimization

- Runs on free GitHub-hosted runners; no paid tools.
- Dev defaults are the smallest sizes that support slots (P0v3, PostgreSQL B1ms); the staging slot shares the plan's instances instead of a second plan.
- Log Analytics has a daily ingestion cap; CI artifacts expire after 3-14 days.

### Operational excellence

- One script per job; the same smoke test runs in CI, in the Azure pipeline and by hand.
- The release report shows per-phase numbers and a timeline, so a failure is diagnosed from the job summary.
- ADRs record why slots, expand/contract, sticky settings, swap with preview, the CI stand-in and zip packages were chosen; the runbook covers local runs, a blocked PR and the Azure release from scratch.

### Performance efficiency

- The release test measures latency through each phase, not only errors; p95 must stay below 500 ms during switches.
- Expand migrations avoid table rewrites (nullable column, no default) and give up after 5 s waiting for a lock.
- Gunicorn threads and a small connection pool per worker; no upstream keep-alive in the test proxy to avoid false 502s.

</details>

<details>
<summary><strong>Design decisions</strong></summary>

| # | Decision | Main reason |
|---|---|---|
| [0001](docs/adr/0001-deployment-slots-not-separate-apps.md) | App Service deployment slots, not two web apps | The switch, warm-up and swap-back are built into the platform |
| [0002](docs/adr/0002-expand-migrate-contract.md) | Expand, migrate, contract for every schema change | Old and new code share the database during a release; rollback needs no restore |
| [0003](docs/adr/0003-sticky-slot-settings.md) | Only slot identity is sticky; `DATABASE_URL` is shared | What was tested in staging is what runs in production |
| [0004](docs/adr/0004-swap-with-preview-and-approval.md) | Swap with preview and an environment approval | Production settings are tested before customers move; the approval is logged |
| [0005](docs/adr/0005-local-proxy-as-stand-in-for-slot-swap.md) | nginx switch under k6 load as the CI stand-in | The release pattern is tested on every pull request without a subscription |
| [0006](docs/adr/0006-code-deploy-not-containers.md) | Zip package on the App Service Python runtime, not a container | Same release proof with no registry and no Docker; the platform patches the runtime |

</details>

<details>
<summary><strong>Project structure</strong></summary>

```text
.
├── .github/
│   ├── workflows/ci.yml              # lint, tests, package, release test, self-test, infra, release gate
│   └── pull_request_template.md      # release safety checklist
├── app/                              # Casewren
│   ├── casewren/                     # Flask app, release table, store, migration runner, seed data
│   │   ├── templates/  static/       # pages and CSS
│   ├── migrations/                   # 0001 baseline, 0002 expand, 0003 migrate, 0004 contract
│   ├── tests/                        # pytest: web, release table, PostgreSQL integration
│   ├── gunicorn.conf.py  pyproject.toml
│   └── requirements*.in / *.txt      # inputs and hash-locked outputs
├── release/                          # k6 traffic script, nginx template (CI stand-in for the slot swap)
├── scripts/                          # one script per job, used by CI and locally
│   ├── release-test.sh  release-self-test.sh  release_report.py  smoke_test.py
│   ├── unit-tests.sh  lint.sh  package-app.sh  gate-iac.sh  check_pipelines.py  quality_gate.py
│   ├── install-system-packages.sh  start-postgres.sh   # PostgreSQL 17 + nginx, no Docker
│   └── install-tools.sh  lib.sh      # pinned, checksum-verified tools
├── config/                           # checkov.yaml, tflint.hcl, ci-tools.in/.txt (hash-locked)
├── infra/                            # Terraform: root + modules/{app-service,postgres,monitoring} with tests
├── pipelines/azure-devops/           # azure-pipelines.yml + templates/ (release to slots; not run here)
└── docs/
    ├── RUNBOOK.md                    # local run, a blocked release, Azure from scratch
    ├── adr/                          # architecture decision records
    ├── diagrams/build_diagrams.py    # generates the SVGs
    └── images/                       # animated SVG diagrams, dark and light
```

</details>

<details>
<summary><strong>Run it yourself</strong></summary>

The full guide is [docs/RUNBOOK.md](docs/RUNBOOK.md): (A) run the app and the release test locally, (B) watch the gate catch a bad release, (C) deploy to Azure with Cloud Shell and release with slots, approval and swap-back (with a cost warning and teardown). Short version, on Linux, WSL 2 (Ubuntu) or GitHub Codespaces with Python 3.13 (no Docker needed):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install --require-hashes -r app/requirements.txt -r app/requirements-dev.txt
bash scripts/install-tools.sh k6 && export PATH="$PWD/.tools/bin:$PATH"
bash scripts/install-system-packages.sh    # PostgreSQL 17 and nginx (sudo)
bash scripts/start-postgres.sh             # prints PG_ADMIN_URL; export it
bash scripts/unit-tests.sh                 # 24 passed, 4 skipped without a database
bash scripts/package-app.sh                # dist/casewren-1.4.0.zip (blue), dist/casewren-1.5.0.zip (green)
bash scripts/release-test.sh               # switch and switch back under load; report in reports/
bash scripts/release-self-test.sh          # two broken releases must be blocked
```

</details>

<details>
<summary><strong>Limitations and next steps</strong></summary>

**Limitations**

- **Nothing is deployed to Azure.** The Terraform is formatted, validated, linted, scanned and unit-tested with a mocked provider; the Azure Pipelines YAML is parsed and checked against the task reference. Neither has been run against a subscription by this repository (runbook part C is the way to do it).
- **The slot swap itself is not tested.** CI tests the release pattern with nginx as a stand-in (ADR 0005). App Service's warm-up, sticky-setting behaviour during swap with preview and Key Vault reference resolution only happen in Azure.
- **Blue is packaged from the current commit** with `VERSION` 1.4.0, not taken from an earlier release, so the test is self-contained (ADR 0005).
- **Database on a public endpoint** with TLS, a firewall rule for Azure services and a temporary rule for the pipeline agent; the app connects with the administrator login. Private access with VNet integration and a least-privilege application role are next steps.
- **No application telemetry SDK.** Application Insights runs availability tests and alerts; request traces from the app need the Azure Monitor OpenTelemetry distro.
- **Local Terraform state** in the runbook; a team would add a remote backend.
- **Linux x86_64 only** for the pinned tool binaries.

**Next steps**

- Private endpoints for PostgreSQL and Key Vault with App Service VNet integration, and a self-hosted agent inside the network for migrations.
- Promote the CI-tested zip to Azure (for example as a release asset), instead of packaging again in the Azure pipeline.
- Gradual traffic shifting (App Service `Testing in production` routing to staging at a percentage) before the full swap.
- Azure Monitor OpenTelemetry in the app, and a post-swap check that compares error rate and latency of the new version with the old one.
- Run the contract migration as its own pipeline stage behind an approval, once the rollback window has passed.

**At 10× scale** (for example several services and many releases a day): each service keeps its own slots and expand/contract migrations; Azure Front Door in front for WAF and custom domains; the release test becomes a reusable workflow, and the swap stages a shared Azure Pipelines template from `resources.repositories`.

</details>

## License

MIT
