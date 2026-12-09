#!/usr/bin/env bash
# Unit and integration tests for the app.
#
# Installs the hash-locked dependencies into the active Python (use a
# virtual environment locally) and runs pytest. The PostgreSQL integration
# tests run when TEST_DATABASE_URL is set (CI sets it to the job's postgres
# service); they drop and recreate that database's public schema.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"

PY="${PYTHON:-python3}"
log "Installing app and test dependencies (--require-hashes)"
"$PY" -m pip install --disable-pip-version-check --quiet --require-hashes \
  -r "$ROOT/app/requirements.txt" -r "$ROOT/app/requirements-dev.txt"

if [ -n "${TEST_DATABASE_URL:-}" ]; then
  log "Integration tests enabled (TEST_DATABASE_URL is set)"
elif [ "${REQUIRE_DATABASE_TESTS:-0}" = "1" ]; then
  die "REQUIRE_DATABASE_TESTS=1 but TEST_DATABASE_URL is not set"
fi

log "pytest"
cd "$ROOT/app"
"$PY" -m pytest --junitxml="$REPORT_DIR/pytest.xml"
