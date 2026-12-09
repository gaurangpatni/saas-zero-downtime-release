#!/usr/bin/env bash
# Start (or stop) a throwaway PostgreSQL server for the tests and the release test.
#
# Usage: bash scripts/start-postgres.sh        start, print the connection URL
#        bash scripts/start-postgres.sh stop   stop it and delete its data
#
# Uses the PostgreSQL programs installed by scripts/install-system-packages.sh
# (major version PG_MAJOR, default 17, the same as Azure: infra/modules/postgres).
# The server listens on 127.0.0.1:PG_PORT (default 5432), keeps its data in
# .pgdata/ (git-ignored) and trusts local connections: it is for tests only and
# never holds real data.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"

PG_MAJOR="${PG_MAJOR:-17}"
PG_PORT="${PG_PORT:-5432}"
PGDATA_DIR="${PGDATA_DIR:-$ROOT/.pgdata}"
BIN="/usr/lib/postgresql/$PG_MAJOR/bin"
URL="postgresql://postgres@127.0.0.1:$PG_PORT/postgres"

if [ "${1:-start}" = stop ]; then
  if [ -d "$PGDATA_DIR" ]; then
    "$BIN/pg_ctl" -D "$PGDATA_DIR" -m fast stop >/dev/null 2>&1 || true
    rm -rf "$PGDATA_DIR"
  fi
  echo "PostgreSQL stopped"
  exit 0
fi

[ -x "$BIN/pg_ctl" ] || die "PostgreSQL $PG_MAJOR not found in $BIN. Run: bash scripts/install-system-packages.sh"
[ "$(id -u)" != 0 ] || die "run this as a normal user, not root (PostgreSQL refuses to run as root)"

if [ ! -f "$PGDATA_DIR/PG_VERSION" ]; then
  log "initdb PostgreSQL $PG_MAJOR in $PGDATA_DIR"
  "$BIN/initdb" -D "$PGDATA_DIR" -U postgres -A trust -E UTF8 --no-instructions >/dev/null
fi
if ! "$BIN/pg_ctl" -D "$PGDATA_DIR" status >/dev/null 2>&1; then
  "$BIN/pg_ctl" -D "$PGDATA_DIR" -l "$PGDATA_DIR/server.log" -w \
    -o "-p $PG_PORT -c listen_addresses=127.0.0.1 -k $PGDATA_DIR" start >/dev/null
fi
"$BIN/pg_isready" -h 127.0.0.1 -p "$PG_PORT" -U postgres >/dev/null || die "PostgreSQL did not start; see $PGDATA_DIR/server.log"
echo "PostgreSQL $PG_MAJOR ready: $URL"
if [ -n "${GITHUB_ENV:-}" ]; then
  echo "PG_ADMIN_URL=$URL" >> "$GITHUB_ENV"
fi
