# 0005. A local nginx switch as the CI stand-in for the slot swap

- Status: accepted
- Date: 2026-12-05

## Context

This repository has no Azure subscription and its CI must be free and need no secrets. The claim "releases cause no downtime and roll back by swapping back" still has to be checked on every change, with real traffic, not only described.

## Decision

`scripts/release-test.sh` runs the release pattern locally in GitHub Actions:

| Azure | CI stand-in |
|---|---|
| production slot, release 1.4.0 | `casewren-1.4.0.zip`, unpacked and run with gunicorn on :8081 (blue) |
| staging slot, release 1.5.0 | `casewren-1.5.0.zip`, unpacked and run with gunicorn on :8082 (green) |
| App Service front end + slot swap | nginx on :8080; switching = rewrite the upstream file + `nginx -s reload` |
| staging slot URL during swap with preview | nginx on :8090, always pointing at the idle colour |
| Azure Database for PostgreSQL | PostgreSQL 17 on the runner (`scripts/start-postgres.sh`), shared by blue and green |
| customers | k6, constant 40 requests/s from before the release until after the switch back |

The gate (`scripts/release_report.py`) fails the job unless there were 0 failed requests, p95 latency stayed below 500 ms, every k6 check passed, and both versions served customer requests. `scripts/release-self-test.sh` runs two broken releases and fails unless both are blocked.

Blue and green are packaged from this one repository by `scripts/package-app.sh`, with a `VERSION` file of 1.4.0 and 1.5.0 (ADR 0006). The differences between the two releases are listed in `app/casewren/releases.py`. In a real release blue is the package already in production; packaging it from the same commit keeps the test self-contained and repeatable.

## Why

- It exercises everything this repository controls: expand-only migrations under load, both versions on one database, readiness and warm-up, a preview check before the switch, the switch and the switch back.
- nginx reload is graceful (old workers finish in-flight requests), like a slot swap from the customer's point of view.
- Every wait in the script is a condition with a deadline, and each phase is held for a fixed number of requests, so the result does not depend on runner speed.
- The 500 ms p95 limit has wide margin over what the test needs on a shared runner (single-digit milliseconds in local runs), so it catches stalls without flaking.

## Consequences

- It does not prove App Service behaviour: the warm-up ping, the swap itself, sticky settings and Key Vault references are covered by Terraform tests and the pipeline definition, and only run for real in Azure (docs/RUNBOOK.md part C).
- Packaging blue from the current commit means a change to 1.4.0's code path in `releases.py` or `store.py` changes "the old version" too. The release table and its tests make such a change visible in review.
- The k6 test is stopped through its REST API when the script is done, so k6 exits with code 103 by design; the report reads the results and decides, not k6's exit code.
