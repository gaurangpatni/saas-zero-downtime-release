#!/usr/bin/env bash
# Zero-downtime release test: blue/green switch and switch back under load.
#
# Usage: bash scripts/release-test.sh [release|contract-too-early|skip-migration]
#
# Local stand-in for the Azure release (docs/adr/0004):
#   App Service production slot  -> blue  (release 1.4.0) on :BLUE_PORT
#   App Service staging slot     -> green (release 1.5.0) on :GREEN_PORT
#   front end + slot swap        -> nginx on :PROXY_PORT, switched by reload
#   staging slot URL (preview)   -> nginx on :PREVIEW_PORT, always the idle colour
#   Azure Database for PostgreSQL-> one PostgreSQL shared by blue and green
#
# Steps, while k6 sends customer traffic to :PROXY_PORT the whole time:
#   1. baseline schema (0001) + demo data, blue live
#   2. expand migration (0002, 0003) under load
#   3. start green, wait for /readyz, warm it up
#   4. preview check: smoke test green through :PREVIEW_PORT
#   5. switch live traffic to green and verify
#   6. switch back to blue (rollback) and verify
# Then the gate: scripts/release_report.py (0 failed requests, p95 below
# P95_MS, both versions served traffic).
#
# Scenarios that must FAIL (scripts/release-self-test.sh):
#   contract-too-early  step 2 also applies 0004 (drops a column blue reads)
#   skip-migration      step 2 is skipped; green never becomes ready
#
# Blue and green run from the release packages (dist/casewren-<version>.zip,
# built by scripts/package-app.sh): the same zips the pipeline deploys. Each is
# unpacked into its own folder and run with gunicorn; nginx is the front end.
#
# Environment:
#   PG_ADMIN_URL   PostgreSQL server to use (any database on it); the test
#                  creates and drops its own database "casewren_release".
#                  scripts/start-postgres.sh starts one and prints the URL.
#   RATE (40 req/s), P95_MS (500), PHASE_REQUESTS (200 requests per phase),
#   GREEN_READY_TIMEOUT (90 s)
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"

SCENARIO="${1:-release}"
case "$SCENARIO" in release | contract-too-early | skip-migration) ;; *) die "unknown scenario: $SCENARIO" ;; esac

BLUE_VERSION="${BLUE_VERSION:-1.4.0}"
GREEN_VERSION="${GREEN_VERSION:-1.5.0}"
DIST="${DIST:-$ROOT/dist}"
PROXY_PORT="${PROXY_PORT:-8080}"
PREVIEW_PORT="${PREVIEW_PORT:-8090}"
BLUE_PORT="${BLUE_PORT:-8081}"
GREEN_PORT="${GREEN_PORT:-8082}"
K6_API="${K6_API:-127.0.0.1:6565}"
RATE="${RATE:-40}"
P95_MS="${P95_MS:-500}"
PHASE_REQUESTS="${PHASE_REQUESTS:-200}"
GREEN_READY_TIMEOUT="${GREEN_READY_TIMEOUT:-90}"

OUT="$REPORT_DIR/release-test/$SCENARIO"
WORK="$(mktemp -d)"
rm -rf "$OUT" && mkdir -p "$OUT" "$WORK/proxy/tmp"
TIMELINE="$OUT/timeline.tsv"
: > "$TIMELINE"
ABORT_REASON=""
K6_PID=""

need python3
need curl
need k6 "Run: bash scripts/install-tools.sh k6"
need nginx "Run: bash scripts/install-system-packages.sh"
need gunicorn "Install the app dependencies: pip install --require-hashes -r app/requirements.txt"
[ -n "${PG_ADMIN_URL:-}" ] || die "set PG_ADMIN_URL to a running PostgreSQL. Run: bash scripts/start-postgres.sh"
for v in "$BLUE_VERSION" "$GREEN_VERSION"; do
  [ -f "$DIST/casewren-$v.zip" ] || die "dist/casewren-$v.zip not found. Run: bash scripts/package-app.sh"
done

# ---- helpers ------------------------------------------------------------------------

now() { date +%s.%N; }

event() { # name detail
  printf '%s\t%s\t%s\n' "$(now)" "$1" "${2:-}" >> "$TIMELINE"
  printf '\n[%s] %s %s\n' "$(date -u +%H:%M:%S)" "$1" "${2:-}"
}

# Poll a URL until it returns 200, or fail after $2 seconds. Every wait in
# this script is a condition with a deadline, never a fixed sleep.
wait_http_ok() { # url timeout_seconds
  local deadline=$((SECONDS + $2))
  until curl -fsS -o /dev/null --max-time 3 "$1" 2>/dev/null; do
    [ "$SECONDS" -lt "$deadline" ] || return 1
    sleep 0.5
  done
}

# Number of requests k6 has completed so far (k6 REST API).
k6_requests() {
  curl -fsS --max-time 2 "http://$K6_API/v1/metrics/http_reqs" 2>/dev/null \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["attributes"]["sample"]["count"])' 2>/dev/null \
    || echo 0
}

# Let customer traffic run through the current state for $1 more requests,
# so every phase is measured with the same amount of load.
hold_traffic() { # requests label
  local start target deadline
  start="$(k6_requests)"
  target=$((start + $1))
  deadline=$((SECONDS + $1 * 4 / RATE + 20))
  while [ "$(k6_requests)" -lt "$target" ]; do
    kill -0 "$K6_PID" 2>/dev/null || die "k6 stopped early; see $OUT/k6.log"
    [ "$SECONDS" -lt "$deadline" ] || die "load generator too slow during: $2"
    sleep 0.5
  done
}

# The version the proxy serves, read from the X-App-Version header.
served_version() { # port
  curl -fsS -o /dev/null -D - --max-time 3 "http://127.0.0.1:$1/api/v1/version" 2>/dev/null \
    | tr -d '\r' | awk -F': ' 'tolower($1)=="x-app-version"{print $2}'
}

# Wait until $3 consecutive fresh requests through port $1 are served by
# version $2 (each curl opens a new connection, so it reaches the new workers).
wait_served_by() { # port version timeout
  local deadline=$((SECONDS + $3)) streak=0
  while [ "$streak" -lt 5 ]; do
    if [ "$(served_version "$1")" = "$2" ]; then streak=$((streak + 1)); else streak=0; fi
    [ "$SECONDS" -lt "$deadline" ] || return 1
    sleep 0.2
  done
}

db_url() { # admin_url database -> same server, other database
  python3 - "$1" "$2" <<'PY'
import sys
from urllib.parse import urlsplit, urlunsplit
u = urlsplit(sys.argv[1])
print(urlunsplit((u.scheme, u.netloc, "/" + sys.argv[2], u.query, u.fragment)))
PY
}

# Unpack each release package into its own folder, like a deployment to a slot.
unpack() { # version -> folder
  local dir="$WORK/app-$1"
  mkdir -p "$dir"
  python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$DIST/casewren-$1.zip" "$dir"
  echo "$dir"
}

# Run Python with the code of one release package. The package's VERSION
# file decides the version it reports (APP_VERSION is cleared on purpose).
app_python() { # version args...
  local dir="$WORK/app-$1"
  shift
  (cd "$dir" && env -u APP_VERSION python3 "$@")
}

app_start() { # color version port
  local color="$1" dir="$WORK/app-$2" port="$3"
  (
    cd "$dir"
    env -u APP_VERSION PORT="$port" SLOT_NAME="$color" \
      nohup gunicorn --config gunicorn.conf.py "casewren:create_app()" > "$OUT/$color.log" 2>&1 &
    echo $! > "$WORK/$color.pid"
  )
}

set_upstream() { # file port
  printf 'server 127.0.0.1:%s;\n' "$2" > "$WORK/proxy/$1.tmp"
  mv -f "$WORK/proxy/$1.tmp" "$WORK/proxy/$1"
}

proxy_start() {
  local dir="$WORK/proxy"
  sed -e "s|__DIR__|$dir|g" -e "s|__PROXY_PORT__|$PROXY_PORT|g" -e "s|__PREVIEW_PORT__|$PREVIEW_PORT|g" \
    "$ROOT/release/nginx.conf.template" > "$WORK/proxy/nginx.conf"
  nginx -p "$WORK/proxy/" -e "$WORK/proxy/error.log" -c "$WORK/proxy/nginx.conf"
}

proxy_reload() {
  nginx -p "$WORK/proxy/" -e "$WORK/proxy/error.log" -c "$WORK/proxy/nginx.conf" -s reload
}

# Switch live traffic: rewrite the upstream, reload, verify.
switch_live() { # port version label
  event "$3" "live traffic -> $2 (:$1)"
  set_upstream live.upstream "$1"
  proxy_reload
  wait_served_by "$PROXY_PORT" "$2" 20
}

stop_k6() {
  if [ -n "$K6_PID" ] && kill -0 "$K6_PID" 2>/dev/null; then
    curl -fsS -o /dev/null --max-time 5 -X PATCH -H 'Content-Type: application/json' \
      -d '{"data":{"type":"status","id":"default","attributes":{"stopped":true}}}' \
      "http://$K6_API/v1/status" || kill -INT "$K6_PID" 2>/dev/null || true
    wait "$K6_PID" 2>/dev/null || true # exit code 103 = stopped through the API; the report decides
  fi
  K6_PID=""
}

# shellcheck disable=SC2329 # invoked by the EXIT trap below
cleanup() {
  stop_k6
  for c in blue green; do
    [ -f "$WORK/$c.pid" ] && kill "$(cat "$WORK/$c.pid")" 2>/dev/null || true
  done
  [ -f "$WORK/proxy/nginx.pid" ] && kill -QUIT "$(cat "$WORK/proxy/nginx.pid")" 2>/dev/null || true
  cp "$WORK/proxy/access.log" "$OUT/proxy-access.log" 2>/dev/null || true
  cp "$WORK/proxy/error.log" "$OUT/proxy-error.log" 2>/dev/null || true
  rm -rf "$WORK" 2>/dev/null || true
}
trap cleanup EXIT

abort() { # reason
  ABORT_REASON="$1"
  event release-aborted "$1"
}

# Something already listening on our ports would answer instead of blue or
# green and make the test meaningless.
for port in "$PROXY_PORT" "$PREVIEW_PORT" "$BLUE_PORT" "$GREEN_PORT"; do
  if curl -s -o /dev/null --max-time 2 "http://127.0.0.1:$port/"; then
    die "port $port is already in use; stop whatever listens there (or set *_PORT)"
  fi
done

# ---- 0. database ----------------------------------------------------------------------

log "Scenario: $SCENARIO ($RATE req/s, p95 limit ${P95_MS} ms)"
log "Unpack dist/casewren-$BLUE_VERSION.zip (blue) and dist/casewren-$GREEN_VERSION.zip (green)"
unpack "$BLUE_VERSION" >/dev/null
unpack "$GREEN_VERSION" >/dev/null

log "Fresh database casewren_release, baseline schema 0001 and demo data (what production runs today)"
DATABASE_URL="$PG_ADMIN_URL" app_python "$BLUE_VERSION" -c '
import os, psycopg
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as c:
    c.execute("DROP DATABASE IF EXISTS casewren_release WITH (FORCE)")
    c.execute("CREATE DATABASE casewren_release")
'
DATABASE_URL="$(db_url "$PG_ADMIN_URL" casewren_release)"
export DATABASE_URL
app_python "$BLUE_VERSION" -m casewren.migrate up --to 1
app_python "$BLUE_VERSION" -m casewren.seed

# ---- 1. blue live, customers arrive -----------------------------------------------------

log "Blue $BLUE_VERSION on :$BLUE_PORT, proxy :$PROXY_PORT (live) and :$PREVIEW_PORT (preview)"
app_start blue "$BLUE_VERSION" "$BLUE_PORT"
wait_http_ok "http://127.0.0.1:$BLUE_PORT/readyz" 60 || die "blue did not become ready"
[ "$(served_version "$BLUE_PORT")" = "$BLUE_VERSION" ] || die "port $BLUE_PORT does not answer as blue $BLUE_VERSION"
set_upstream live.upstream "$BLUE_PORT"
set_upstream preview.upstream "$GREEN_PORT"
proxy_start
wait_served_by "$PROXY_PORT" "$BLUE_VERSION" 30 || die "proxy does not serve blue"

log "k6: $RATE requests/s to :$PROXY_PORT until the release is finished"
BASE_URL="http://127.0.0.1:$PROXY_PORT" RATE="$RATE" P95_MS="$P95_MS" \
  BLUE_VERSION="$BLUE_VERSION" GREEN_VERSION="$GREEN_VERSION" RUN_ID="${GITHUB_RUN_ID:-$$}" \
  K6_NO_USAGE_REPORT=true \
  k6 run --quiet --no-color --address "$K6_API" \
  --summary-export "$OUT/k6-summary.json" --out "json=$OUT/k6-points.json.gz" \
  "$ROOT/release/k6-release.js" > "$OUT/k6.log" 2>&1 &
K6_PID=$!
deadline=$((SECONDS + 30))
until [ "$(k6_requests)" -gt 0 ]; do
  kill -0 "$K6_PID" 2>/dev/null || die "k6 did not start; see $OUT/k6.log"
  [ "$SECONDS" -lt "$deadline" ] || die "k6 sent no requests within 30 s"
  sleep 0.5
done
event baseline "blue $BLUE_VERSION serves all traffic"
hold_traffic "$PHASE_REQUESTS" baseline

# ---- 2. expand migration under load --------------------------------------------------------

case "$SCENARIO" in
  skip-migration)
    event expand "SKIPPED on purpose (scenario skip-migration)" ;;
  contract-too-early)
    event expand "migrate up --allow-contract (0002, 0003 AND 0004: wrong on purpose)"
    app_python "$GREEN_VERSION" -m casewren.migrate up --allow-contract ;;
  *)
    event expand "migrate up (0002 expand, 0003 backfill; 0004 contract held back)"
    app_python "$GREEN_VERSION" -m casewren.migrate up ;;
esac
hold_traffic "$PHASE_REQUESTS" expand

# ---- 3. green: start, ready, warm up --------------------------------------------------------

event green-start "green $GREEN_VERSION on :$GREEN_PORT"
app_start green "$GREEN_VERSION" "$GREEN_PORT"
if wait_http_ok "http://127.0.0.1:$GREEN_PORT/readyz" "$GREEN_READY_TIMEOUT" \
  && [ "$(served_version "$GREEN_PORT")" = "$GREEN_VERSION" ]; then
  # Same idea as WEBSITE_SWAP_WARMUP_PING_PATH on App Service: first requests
  # open database connections and fill caches before customers arrive.
  for _ in $(seq 1 20); do
    curl -fsS -o /dev/null --max-time 5 "http://127.0.0.1:$GREEN_PORT/" || true
    curl -fsS -o /dev/null --max-time 5 "http://127.0.0.1:$GREEN_PORT/api/v1/workspaces" || true
  done
  event green-ready "readyz 200, warmed up"
else
  curl -sS --max-time 3 "http://127.0.0.1:$GREEN_PORT/readyz" > "$OUT/green-readyz.json" 2>&1 || true
  abort "green not ready within ${GREEN_READY_TIMEOUT}s: $(head -c 300 "$OUT/green-readyz.json")"
fi

# ---- 4. preview check (swap with preview) -----------------------------------------------------

if [ -z "$ABORT_REASON" ]; then
  log "Preview check through :$PREVIEW_PORT (stand-in for the staging slot URL during swap with preview)"
  if python3 "$ROOT/scripts/smoke_test.py" "http://127.0.0.1:$PREVIEW_PORT" \
      --expect-version "$GREEN_VERSION" --wait-ready 10 | tee "$OUT/smoke-preview.log"; then
    event preview-passed "smoke test on preview passed"
  else
    abort "preview smoke test failed; live traffic stays on blue"
  fi
fi

# ---- 5. switch to green, 6. switch back ---------------------------------------------------------

if [ -z "$ABORT_REASON" ]; then
  if switch_live "$GREEN_PORT" "$GREEN_VERSION" switch; then
    event switch-verified "5 fresh requests in a row answered by $GREEN_VERSION"
    python3 "$ROOT/scripts/smoke_test.py" "http://127.0.0.1:$PROXY_PORT" --expect-version "$GREEN_VERSION" \
      > "$OUT/smoke-after-switch.log" || abort "smoke test after switch failed"
    hold_traffic "$PHASE_REQUESTS" "green live"

    # Rollback drill: blue still runs, and the expanded schema still suits it.
    switch_live "$BLUE_PORT" "$BLUE_VERSION" switchback || abort "switch back not verified"
    [ -n "$ABORT_REASON" ] || event switchback-verified "5 fresh requests in a row answered by $BLUE_VERSION"
    hold_traffic "$PHASE_REQUESTS" "blue live again"
  else
    abort "switch to green not verified within 20 s"
    switch_live "$BLUE_PORT" "$BLUE_VERSION" switchback || true
  fi
else
  hold_traffic "$PHASE_REQUESTS" "after abort"
fi

event end "stopping load"
stop_k6

# ---- gate -------------------------------------------------------------------------------------------

log "Gate"
set +e
python3 "$ROOT/scripts/release_report.py" --dir "$OUT" --scenario "$SCENARIO" --p95-ms "$P95_MS" \
  --blue "$BLUE_VERSION" --green "$GREEN_VERSION" --rate "$RATE" --abort-reason "$ABORT_REASON"
rc=$?
set -e
exit "$rc"
