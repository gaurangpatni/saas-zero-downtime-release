#!/usr/bin/env bash
# Lint: Python (Ruff), shell scripts (ShellCheck), the GitHub Actions
# workflow (actionlint, which also runs ShellCheck on every `run:` block).
#
# Usage: bash scripts/lint.sh
# Needs: ruff (app/requirements-dev.txt), shellcheck and actionlint
#        (bash scripts/install-tools.sh shellcheck actionlint).
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
need ruff "Run: pip install --require-hashes -r app/requirements.txt -r app/requirements-dev.txt"
need shellcheck "Run: bash scripts/install-tools.sh shellcheck"
need actionlint "Run: bash scripts/install-tools.sh actionlint"

cd "$ROOT"
log "ruff check and ruff format --check"
ruff check --config app/pyproject.toml app scripts docs/diagrams
ruff format --check --config app/pyproject.toml app scripts docs/diagrams

log "shellcheck scripts/*.sh"
shellcheck --external-sources --source-path=SCRIPTDIR scripts/*.sh

log "actionlint"
actionlint -no-color .github/workflows/ci.yml

result "Lint" PASS "ruff, shellcheck, actionlint clean"
