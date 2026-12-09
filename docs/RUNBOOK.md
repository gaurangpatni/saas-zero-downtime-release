# Runbook: run the release test, watch it catch a bad release, release on Azure

> **What has been run where.** Parts A and B run on every pull request in this repository's GitHub Actions workflow and were run locally while building it. **Part C (Azure) has not been executed by this repository's CI**, and nothing in this repository has been deployed to Azure: the Terraform is validated and unit-tested with a mocked provider, and the Azure Pipelines YAML is parsed and checked against the task reference. The steps follow the current Azure portal and Azure DevOps UI; check each expected result as you go and use the [troubleshooting table](#troubleshooting) if something differs.

This guide takes you from nothing to watching a real zero-downtime release: first on your own computer, then on Azure. You don't need to know Terraform or Azure DevOps, and you don't need Docker at all. Every step says **what to do**, **what it does** and **what you should see**.

**Time:** about 45 minutes for Parts A and B; about 2 hours for Part C the first time.
**Cost:** Parts A and B are free. Part C creates paid Azure resources: read [C0](#c0-cost-warning) first and run the [teardown](#teardown) the same day.

## Contents

| Part | What you do | Where | Time |
|---|---|---|---|
| [Before you start](#before-you-start) | Check you have the accounts and tools | Browser | 5 min |
| [A](#part-a-run-the-app-and-the-zero-downtime-release-test-locally) | Run the app and the zero-downtime release test | Your computer or GitHub Codespaces | 30 min |
| [B](#part-b-see-the-gate-catch-a-bad-release) | Watch the release gate block two broken releases, protect `main` | Your computer + GitHub | 15 min |
| [C](#part-c-deploy-to-azure-and-release-with-slots) | Deploy to Azure and release with a staging slot, approval and swap-back | Azure Cloud Shell + Azure DevOps | 2 h |
| [Teardown](#teardown) | Delete everything Part C created | Azure Cloud Shell | 10 min |
| [Troubleshooting](#troubleshooting) | If a step does not show what it should | | |

## How the pieces fit

```text
 Locally and in CI (Parts A and B)                 On Azure (Part C)
 ─────────────────────────────────                 ─────────────────
 k6 sends 40 requests/s ──► nginx (live :8080)     Customers ──► App Service "production" slot (old version)
                             │                                      ▲ swap
                             ├──► blue  = 1.4.0                    App Service "staging" slot (new version)
                             └──► green = 1.5.0                     │
 1. blue serves everyone                            1. Pipeline deploys the new version to staging
 2. database gets new columns (expand)              2. database gets new columns (expand)
 3. green starts, is checked on :8090               3. smoke test on the staging URL
 4. nginx switches to green, then back              4. swap with preview, a person approves
 5. the gate counts failed requests (must be 0)     5. swap completes; swap back if anything fails
```

The local test is the same release pattern in miniature: the nginx switch plays the part of Azure's slot swap, so the pattern is proven on every pull request without an Azure account.

**Words you'll meet**

| Word | Meaning |
|---|---|
| Blue / green | The version customers use now (blue) and the new one (green) |
| Deployment slot | A second copy of an Azure web app with its own URL. You put the new version there, check it, then swap |
| Swap | Azure switches which slot gets customer traffic, without restarting either version |
| Expand / contract migration | Change the database in two releases: first only add (expand), remove old columns later (contract), so old and new code both work during the release |
| Release gate | The final CI check. It stays red unless every other check passed and the release served customers with 0 failed requests |
| k6 | A load-testing tool that keeps sending requests during the release, so a failed request is caught |
| Package | One zip file per release (app code, database migrations, locked dependency list, `VERSION`). The same kind of zip runs in CI and on Azure |

## Before you start

| What | Why |
|---|---|
| A GitHub account with your copy of this repository (public) | Parts B and C. GitHub Actions is free for public repositories. |
| A Linux x86_64 terminal (Ubuntu or Debian) with **Python 3.13**, `git`, `curl` and `sudo` | Part A. The tool binaries are pinned for Linux x86_64. On Windows use WSL 2 (Ubuntu); on a Mac use GitHub Codespaces. No Docker needed. |
| (Part C only) An Azure subscription where you are **Owner**, and a Microsoft account for Azure DevOps | Creating resources, role assignments and the service connection. **Part C costs money** (see C0). |

**Easiest option: GitHub Codespaces.** On your repository page click **Code > Codespaces > Create codespace on main**. It has Python, git, curl and sudo.

**Conventions:** lines starting with `#` inside a code block are comments. Every step shows the command and the **expected result**. Run all commands from the repository root.

---

## Part A. Run the app and the zero-downtime release test locally

### A1. Get the code and create a virtual environment

```bash
git clone https://github.com/<your-user>/saas-zero-downtime-release.git
cd saas-zero-downtime-release
python3 -m venv .venv
source .venv/bin/activate
python --version
```

**Expected:** `Python 3.13.x` and your prompt starts with `(.venv)`. Another 3.x version usually works for Part A; CI uses 3.13.

### A2. Install the tools: app dependencies, k6, PostgreSQL 17 and nginx

```bash
pip install --require-hashes -r app/requirements.txt -r app/requirements-dev.txt
bash scripts/install-tools.sh k6
export PATH="$PWD/.tools/bin:$PATH"
bash scripts/install-system-packages.sh
```

**What it does:** installs the app's Python packages (each checked against the hash in the lock file); downloads k6 2.4.0 from GitHub releases into `.tools/bin` and checks its SHA-256; installs PostgreSQL 17 from the PostgreSQL project's signed apt repository and nginx from Ubuntu (asks for your `sudo` password). The same script runs in CI. **Expected:** the last lines are `k6 v2.4.0 (...)`, `postgres (PostgreSQL) 17.x` and `nginx version: nginx/1.x`.

### A3. Unit and integration tests

Start a throwaway PostgreSQL 17 (the same version as CI and Azure), then run the tests against it:

```bash
bash scripts/start-postgres.sh
export PG_ADMIN_URL=postgresql://postgres@127.0.0.1:5432/postgres
TEST_DATABASE_URL="$PG_ADMIN_URL" bash scripts/unit-tests.sh
```

**What it does:** `start-postgres.sh` creates a database server in `.pgdata/` (ignored by git) that only listens on your own computer, and prints `PostgreSQL 17 ready: postgresql://postgres@127.0.0.1:5432/postgres`. Run it as your normal user, not with `sudo`. **Expected:** `28 passed`. Without `TEST_DATABASE_URL` the four PostgreSQL tests are skipped (`24 passed, 4 skipped`).

> The integration tests drop and recreate the `public` schema of that database. Only point `TEST_DATABASE_URL` at a throwaway database.

### A4. Try the app

```bash
export DATABASE_URL="$PG_ADMIN_URL"
cd app
python -m casewren.migrate up      # 0001, 0002, 0003; 0004 (contract) is held back
python -m casewren.seed
APP_VERSION=1.5.0 gunicorn --config gunicorn.conf.py "casewren:create_app()"
```

**Expected:** the migration prints `applying 0001_initial.sql` ... `skipped  0004_contract_drop_name.sql (contract: needs --allow-contract)` and `schema version 0003`; Gunicorn prints `Listening at: http://0.0.0.0:8080`. Open <http://localhost:8080>: the workspace dashboard, with `v1.5.0 local` in the header. Try <http://localhost:8080/readyz> and <http://localhost:8080/api/v1/workspaces>. Stop with `Ctrl+C`, then:

```bash
cd ..
unset DATABASE_URL
```

Leave PostgreSQL running for A6 and Part B. When you are done for the day, stop it and delete its data with `bash scripts/start-postgres.sh stop`.

### A5. Package the blue and green releases

```bash
bash scripts/package-app.sh
```

**What it does:** builds one zip per release, the same kind of file the Azure pipeline deploys to the staging slot: the app code, the migrations, `gunicorn.conf.py`, `requirements.txt` and a `VERSION` file. Then it unpacks each zip and checks the files and the version the app reports. **Expected:**

```text
dist/casewren-1.4.0.zip 28K VERSION=1.4.0
dist/casewren-1.5.0.zip 28K VERSION=1.5.0
[PASS] Package: casewren-1.4.0.zip casewren-1.5.0.zip built and checked
```

### A6. The zero-downtime release test

```bash
bash scripts/release-test.sh
```

**What it does** (about one minute): unpacks both zips into a temporary folder, creates the database `casewren_release` on the PostgreSQL from A3 (`PG_ADMIN_URL`) with the baseline schema and demo data, starts blue (1.4.0) with gunicorn on :8081 and nginx on :8080 (live) and :8090 (preview), and starts k6 at 40 requests/s against :8080. While k6 runs it applies the expand migration, starts green (1.5.0) on :8082, waits for `/readyz`, warms it up, smoke-tests it through :8090, switches :8080 to green, verifies, switches back to blue and verifies again. Then it stops k6 and runs the gate. Ports 8080, 8081, 8082, 8090 and 6565 must be free. If you opened a new terminal, run `source .venv/bin/activate`, `export PATH="$PWD/.tools/bin:$PATH"` and the `export PG_ADMIN_URL=...` line from A3 again first.

**Expected:** timestamped steps (`baseline`, `expand`, `green-start`, `green-ready`, `preview-passed`, `switch`, `switch-verified`, `switchback`, `switchback-verified`, `end`), then a report like this (your numbers will differ):

```text
### Release test: `release` - PASSED

| Check | Result | Detail |
|---|---|---|
| Release completed (no abort) | PASS | all steps done |
| Failed requests | PASS | 0 of 1070 |
| p95 latency below 500 ms | PASS | 3.2 ms |
| Both versions served customers | PASS | 1.4.0: 805, 1.5.0: 265 |
| All k6 thresholds passed | PASS | 5 passed |
| All k6 checks passed (status, version header, API contract) | PASS | all passed |
```

followed by a per-phase table (requests, failed, p95 and which version served them in each phase). Everything is in `reports/release-test/release/`: `report.md`, `verdict.json`, the k6 summary and raw results, the timeline, smoke-test output and the logs of blue, green and nginx. The script exits 0.

---

## Part B. See the gate catch a bad release

### B1. The built-in self-test: two broken releases

```bash
bash scripts/release-self-test.sh
```

**What it does:** runs the release test twice with a deliberate mistake.

| Scenario | Mistake | What must happen |
|---|---|---|
| `contract-too-early` | the release also applies `0004`, which drops `workspaces.name` while blue still reads it | blue answers 500 to customers; the gate fails on failed requests |
| `skip-migration` | the expand migration is skipped | green never becomes ready (`missing_columns: workspaces.display_name`), the preview check stops the release before the switch, customers stay on blue with **0 failed requests** |

**Expected:** each run prints its own `FAILED` report (that is the gate blocking), followed by

```text
[PASS] Self-test contract-too-early: blocked as expected (customers got errors after migration 0004 dropped a column blue reads)
[PASS] Self-test skip-migration: blocked as expected (green never ready, release stopped before the switch, 0 failed requests)
Self-test passed: both broken releases were blocked.
```

The `skip-migration` run waits 20 seconds for green to become ready before giving up.

### B2. Make the release gate a required check (once)

1. Make sure CI has run at least once on `main` (the **Actions** tab shows a green `ci` run). GitHub only offers checks it has seen.
2. **Settings > Rules > Rulesets > New ruleset > New branch ruleset.**
3. Name: `protect-main`. Enforcement status: **Active**. Target branches: **Add target > Include default branch**. Leave **Restrict deletions** and **Block force pushes** ticked.
4. Tick **Require a pull request before merging** and **Require status checks to pass**. Under the latter click **Add checks**, type `Release gate` and select it.
5. **Create**.

**Expected:** the ruleset is listed as Active; a pull request cannot be merged unless `Release gate` passed.

### B3. Open a pull request with a subtle release bug

Release 1.5.0 reads `COALESCE(display_name, name)` so that workspaces written by blue during the release still have a name. Remove the fallback:

```bash
git switch -c demo/forgot-the-fallback
sed -i 's/name_expr = "COALESCE(w.display_name, w.name)"/name_expr = "w.display_name"/' app/casewren/store.py
git commit -am "demo: read display_name without fallback"
git push -u origin demo/forgot-the-fallback
```

Open a pull request for the branch on GitHub.

**Expected** (about 5 minutes):

- **Unit + integration tests** fails: `test_expand_migrate_keeps_blue_and_green_working_on_one_database` sees `None` instead of the name blue wrote. Because `package` needs this job, the release jobs are skipped and **Release gate** shows `BLOCKED by Unit + integration tests, Package, ...`.
- To see the release test catch it too, run it locally on the branch: `bash scripts/package-app.sh && bash scripts/release-test.sh`. The report shows `0 failed requests` but `All k6 checks passed ... FAIL | 'list: every workspace has a name' failed 36x` (the number varies): after the switch, workspaces created by blue during the release are listed without a name. The script exits 1.

Close the pull request and delete the branch afterwards.

---

## Part C. Deploy to Azure and release with slots

> **Not executed by this repository's CI.** Read C0 before you start.

### C0. Cost warning

Part C creates billable resources: an App Service plan (P0v3; slots need Standard S1 or higher), a PostgreSQL flexible server (Burstable B1ms), Key Vault, Log Analytics and Application Insights with availability tests. App Service and PostgreSQL are billed for every hour they exist, whether or not anyone uses them. Check the [Azure pricing calculator](https://azure.microsoft.com/pricing/calculator/) for your region, do Part C in one sitting and run the [teardown](#teardown) the same day.

### C1. Open Azure Cloud Shell and choose the subscription

1. Sign in to <https://portal.azure.com>, click the **Cloud Shell** icon in the top bar and choose **Bash**. If asked, create the storage it needs.
2. Run:

```bash
az account list --query "[].{name:name, id:id, isDefault:isDefault}" -o table
az account set --subscription "<subscription name or id>"
export ARM_SUBSCRIPTION_ID="$(az account show --query id -o tsv)"
for ns in Microsoft.Web Microsoft.DBforPostgreSQL Microsoft.KeyVault \
          Microsoft.OperationalInsights Microsoft.Insights Microsoft.ManagedIdentity; do
  az provider register --namespace "$ns" --output none
done
```

**Expected:** the table lists your subscriptions; the register loop prints nothing.

### C2. Terraform apply

Cloud Shell has Terraform installed. This project needs **1.11 or newer** (write-only arguments keep the database password out of state):

```bash
terraform version
```

If it is older than 1.11, install the pinned version into `~/bin` (checksum verified):

```bash
mkdir -p ~/bin && cd ~
curl -fsSLo tf.zip https://releases.hashicorp.com/terraform/1.17.3/terraform_1.17.3_linux_amd64.zip
echo "c020da3e2b9e6ab1484119034bfe4233aa2b1669fc10e2455edded020ccd0510  tf.zip" | sha256sum --check
unzip -o tf.zip terraform -d ~/bin && rm tf.zip && export PATH="$HOME/bin:$PATH" && terraform version
```

Then:

```bash
cd ~/clouddrive   # persisted between sessions; Terraform state lives here (ephemeral session: use cd ~ and keep it open until teardown)
git clone https://github.com/<your-user>/saas-zero-downtime-release.git
cd saas-zero-downtime-release/infra
cp dev.tfvars.example dev.tfvars
terraform init
terraform apply -var-file=dev.tfvars
```

Type `yes` when asked. **Expected:** `Plan: 25 to add`; the apply takes 10-20 minutes (PostgreSQL is the slowest) and ends with outputs:

```text
key_vault_name       = "kv-casewren-dev-xxxx"
postgres_server_name = "psql-casewren-dev-xxxx"
production_url       = "https://app-casewren-dev-xxxx.azurewebsites.net"
resource_group_name  = "rg-casewren-dev"
staging_url          = "https://app-casewren-dev-xxxx-staging.azurewebsites.net"
sticky_setting_names = ["PUBLIC_BASE_URL", "SLOT_NAME"]
web_app_name         = "app-casewren-dev-xxxx"
```

Both slots show an error page for now: they are set up for Python 3.13 with the start command, but no code is deployed yet. The first pipeline run deploys it.

Check that the slot settings are sticky:

```bash
az webapp config appsettings list -g rg-casewren-dev -n "$(terraform output -raw web_app_name)" \
  --query "[?slotSetting].name" -o tsv
```

**Expected:** `PUBLIC_BASE_URL` and `SLOT_NAME`.

### C3. Azure DevOps project and service connection (workload identity federation)

1. Go to <https://dev.azure.com>, sign in, create an organization if you have none, then **New project** named `casewren` (private).
2. **Project settings > Service connections > New service connection > Azure Resource Manager > Next.**
3. Identity type **App registration (automatic)**, credential **Workload identity federation**.
4. Scope level **Subscription**: pick your subscription, and as **Resource group** pick `rg-casewren-dev`.
5. Service connection name: `casewren-azure`. Leave **Grant access permission to all pipelines** unticked (you authorize the pipeline on its first run). **Save**.

**Expected:** the connection is listed. Azure DevOps created an app registration with a federated credential (no secret) and gave it **Contributor** on the resource group, which covers deploying to slots, swapping and PostgreSQL firewall rules.

Give it the one data-plane role Terraform knows about (read the database secret for the migration). Open the service connection, click **Manage App registration**, copy the **Application (client) ID**, then in Cloud Shell:

```bash
SP_OBJECT_ID="$(az ad sp show --id <application-client-id> --query id -o tsv)"
terraform apply -var-file=dev.tfvars -var "release_pipeline_principal_id=$SP_OBJECT_ID"
```

**Expected:** `1 added` (Key Vault Secrets User on the vault).

### C4. Environments with an approval

1. **Pipelines > Environments > New environment**, name `casewren-staging`, resource **None**, **Create**. No checks.
2. **New environment**, name `casewren-production`, resource **None**, **Create**. Open it, **... > Approvals and checks > + > Approvals**, add yourself as approver, set a timeout (for example 1 hour), **Create**.

**Expected:** two environments; `casewren-production` shows one check.

### C5. Variable group

**Pipelines > Library > + Variable group**, name `casewren-release`, add four variables with the values of `terraform output` (C2):

| Variable | Value from |
|---|---|
| `resourceGroupName` | `resource_group_name` |
| `webAppName` | `web_app_name` |
| `keyVaultName` | `key_vault_name` |
| `postgresServerName` | `postgres_server_name` |

**Save.**

### C6. Create the pipeline and release 1.4.0

1. **Pipelines > New pipeline > GitHub** (authorize the Azure Pipelines app for your repository) **> select the repository > Existing Azure Pipelines YAML file**, path `/pipelines/azure-devops/azure-pipelines.yml`, **Continue**.
2. Click the arrow next to **Run** and choose **Save** (do not run yet), then **Run pipeline**. Set **Release version** to `1.4.0`, leave **What to run** on `release`, **Run**.
3. The run waits for permissions: click **View** and **Permit** the service connection, the variable group and both environments.

**Expected, stage by stage:**

| Stage | What you see |
|---|---|
| Test and package | pytest `24 passed, 4 skipped`, then `[PASS] Package: casewren-1.4.0.zip built and checked`; artifact `package` published |
| Deploy to staging slot | the AzureWebApp task deploys `casewren-1.4.0.zip` to the staging slot; the log shows App Service installing `requirements.txt`, then success |
| Database expand migration | agent IP, `applying 0001_initial.sql` ... `schema version 0003`, then the firewall rule is deleted |
| Smoke test staging slot | `Smoke test passed (1.4.0)`; slot `staging` |
| Swap with preview (phase 1) | the staging URL now answers with `X-App-Slot: production`; smoke test passes |
| Approve and complete swap | the run waits: **Review > Approve** |
| Post-swap verification | `Smoke test passed (1.4.0)` against the production URL |
| Cancel swap / Swap back | **skipped** (nothing failed) |

Open the production URL: the header shows `v1.4.0 production`.

### C7. Release 1.5.0 with swap with preview

**Run pipeline** again with **Release version** `1.5.0`.

- After **Smoke test staging slot**, open the staging URL in a browser: `v1.5.0 staging`. Production still shows `v1.4.0 production`.
- After **Swap with preview** the staging URL shows `v1.5.0 production`: the new code runs with production's sticky settings, while customers are still on 1.4.0.
- Before you approve, run in Cloud Shell: `curl -sI "$(terraform output -raw production_url)/healthz" | grep -i x-app` (expected: `x-app-version: 1.4.0`, `x-app-slot: production`).
- **Approve.** After **Complete Swap** the same command shows `x-app-version: 1.5.0`, and the staging URL shows `v1.4.0 staging`: the previous version is still running there, warm.

### C8. Roll back by swapping back

**Run pipeline** with **What to run** = `swap-back` (Release version stays `1.5.0`, the version you are rolling back from). Only the **Swap back (rollback)** stage runs: it sees no pending swap, runs **Swap Slots**, then smoke-tests production expecting any version except 1.5.0. No approval is needed.

**Expected:** production shows `v1.4.0 production` again; the database is untouched (1.4.0 works with the expanded schema).

To see the automatic path, run a 1.5.0 release and **Reject** the approval: the **Cancel swap with preview** stage runs **Cancel Swap** and production never changes.

---

## Teardown

In Cloud Shell:

```bash
cd ~/clouddrive/saas-zero-downtime-release/infra
terraform destroy -var-file=dev.tfvars -var "release_pipeline_principal_id=$SP_OBJECT_ID"
```

Type `yes`. **Expected:** `Destroy complete!` after 5-15 minutes. Then:

- The Key Vault stays soft-deleted for 7 days (purge protection is on); it costs nothing and its name has a random suffix, so a new deployment is not blocked.
- In Azure DevOps, delete the `casewren-azure` service connection (this also deletes its app registration) or the whole project: **Project settings > Overview > Delete**.
- `az group list -o table` should no longer list `rg-casewren-dev`.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `release-test.sh`: `port 8080 is already in use` | another program (often a previous run or a dev server) listens there | stop it, or set `PROXY_PORT`, `PREVIEW_PORT`, `BLUE_PORT`, `GREEN_PORT` |
| `dist/casewren-1.4.0.zip not found` | packages not built | `bash scripts/package-app.sh` |
| `set PG_ADMIN_URL to a running PostgreSQL` or `connection refused` on 5432 | PostgreSQL not started, or a new terminal | `bash scripts/start-postgres.sh`, then `export PG_ADMIN_URL=postgresql://postgres@127.0.0.1:5432/postgres` |
| `start-postgres.sh`: `run this as a normal user, not root` | started with `sudo` | run it without `sudo` |
| `nginx not found` or `gunicorn not found` | A2 not done, or the virtual environment is not active | `source .venv/bin/activate`, then A2 |
| `k6 not found` | `.tools/bin` not on `PATH` | `export PATH="$PWD/.tools/bin:$PATH"` |
| Release test `FAILED` on p95 only, on a slow laptop | CPU starved (other programs, power saving) | close other work and rerun; or `P95_MS=1000 bash scripts/release-test.sh` to compare |
| `checksum mismatch for https://...` | a download was replaced or truncated | rerun once; if it persists, do not edit the checksum: check the release page |
| `terraform apply`: `403 ... does not have secrets set permission` on `database-url` | the new Key Vault role assignment takes a few minutes to apply | wait 2-5 minutes and run `terraform apply` again |
| `terraform apply`: name already taken (Key Vault, web app) | global name clash | `terraform apply -replace=random_string.suffix -var-file=dev.tfvars` |
| `terraform apply`: SKU or region not available | P0v3 or PostgreSQL B1ms not offered in that region for your subscription | set `location`, `app_service_sku = "S1"` or `postgres_sku` in `dev.tfvars` |
| Pipeline: `There was a resource authorization issue` | first use of the service connection, variable group or environment | open the run, **View > Permit** |
| Deploy stage fine, slot shows `Application Error` | the app did not start (dependency install failed, or it cannot reach Key Vault yet) | **Web app > Deployment slots > staging > Log stream**; wait a few minutes after the first `terraform apply` |
| Migration stage: `connection timed out` | firewall rule not applied yet or the agent IP lookup failed | rerun the stage; check **PostgreSQL > Networking** for the `pipeline-<id>` rule |
| Smoke test on staging: `ready within 300s: HTTP 503 ... missing_columns` | the migration stage did not run or failed | rerun the pipeline from **Database expand migration** |
| `AzureKeyVault@2`: `does not have secrets get permission` | `release_pipeline_principal_id` not applied | step C3, second part |
| Rollback stage `Swap Slots` after a manual run swapped twice | swap-back is a toggle | run `swap-back` again to return, then check versions with `curl -sI <url>/healthz` |
