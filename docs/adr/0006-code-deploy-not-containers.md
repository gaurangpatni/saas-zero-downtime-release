# 0006. Deploy the app as a zip package, not as a container

- Status: accepted
- Date: 2026-12-09

## Context

The first version of this repository built a Docker image for each release, pushed it to Azure Container Registry and deployed it to the staging slot with `AzureWebAppContainer@1`. CI started blue, green, nginx and PostgreSQL as containers.

The subject of this project is the release pattern: slots, expand/contract migrations, the preview check, the swap and the swap back. The container added a registry, two role assignments (AcrPull, AcrPush), a Dockerfile to harden and scan, and Docker as a prerequisite for anyone running the runbook, without changing how the release itself works. App Service runs Python apps directly from code on a Microsoft-maintained runtime.

## Decision

- `scripts/package-app.sh` builds one zip per release: `casewren/`, `migrations/`, `gunicorn.conf.py`, the hash-locked `requirements.txt` and a `VERSION` file. The app reads its version from that file (`app/casewren/releases.py`), so the package says which release it is.
- Azure: both slots use the App Service **Python 3.13** runtime with the start command `gunicorn --config gunicorn.conf.py --bind=0.0.0.0:8000 'casewren:create_app()'` and `SCM_DO_BUILD_DURING_DEPLOYMENT=true`, so App Service installs `requirements.txt` during the deployment (`infra/modules/app-service`). The pipeline publishes the zip as an artifact, deploys it with `AzureWebApp@1` to the staging slot and runs the migration from the same zip.
- CI and the runbook: PostgreSQL 17 from the PostgreSQL project's signed apt repository and nginx from Ubuntu, run as plain processes (`scripts/install-system-packages.sh`, `scripts/start-postgres.sh`). The release test unpacks the same zips and runs them with gunicorn.

## Why

- Fewer moving parts for the same proof: no registry, no image scanning, no registry roles, no Docker on the reader's machine.
- The runtime (OS and Python patches) is maintained by the platform instead of by this repository.
- What CI tests and what Azure runs are the same kind of artifact, built by the same script.

## Consequences

- App Service installs the dependencies during each deployment, so a deployment takes longer than pulling a prebuilt image, and it needs the Python package index to be reachable. This happens on the staging slot, before any customer traffic moves.
- The Python version is set in two places that must agree: `PYTHON_VERSION` in `.github/workflows/ci.yml` and `python_version` in the app-service module (checked by its terraform test). PostgreSQL 17 is likewise pinned in CI (`PG_MAJOR`) and in the postgres module.
- The runbook needs Ubuntu or Debian with `sudo` (WSL 2 or Codespaces on other systems) instead of Docker.
