#!/usr/bin/env bash
# Self-test of the release gate: two broken releases that the gate must stop.
#
# Usage: bash scripts/release-self-test.sh
# (same environment variables as scripts/release-test.sh)
#
#   contract-too-early  runs migration 0004 (drops workspaces.name) while blue
#                       still serves traffic. Expected: the gate FAILS because
#                       customers got errors (failed requests > 0).
#   skip-migration      starts green without its expand migration. Expected:
#                       green never becomes ready, the preview check stops the
#                       release before the switch, and customers see no error
#                       (failed requests == 0) because traffic stays on blue.
#
# Passes only if both runs are blocked for the expected reason. Proves the
# gate and the preview check actually stop bad releases.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"

export GREEN_READY_TIMEOUT="${GREEN_READY_TIMEOUT:-20}"
export RELEASE_REPORT_TO_SUMMARY=0
failures=0
rows=()

expect() { # scenario python-condition description
  local scenario="$1" condition="$2" description="$3" rc verdict
  log "Self-test: $scenario (must be blocked: $description)"
  set +e
  bash "$ROOT/scripts/release-test.sh" "$scenario"
  rc=$?
  set -e
  verdict="$REPORT_DIR/release-test/$scenario/verdict.json"
  if [ "$rc" -eq 1 ] && [ -f "$verdict" ] && python3 - "$verdict" "$condition" <<'PY'
import json, sys
v = json.load(open(sys.argv[1]))
sys.exit(0 if eval(sys.argv[2], {}, {"v": v}) else 1)  # noqa: S307 (condition is a constant in this script)
PY
  then
    rows+=("| \`$scenario\` | blocked as expected | $description |")
    result "Self-test $scenario" PASS "blocked as expected ($description)"
  else
    rows+=("| \`$scenario\` | NOT blocked as expected (exit $rc) | $description |")
    result "Self-test $scenario" FAIL "exit $rc; expected exit 1 and: $description"
    failures=$((failures + 1))
  fi
}

expect contract-too-early \
  'v["failed_requests"] > 0 and not v["passed"]' \
  "customers got errors after migration 0004 dropped a column blue reads"
expect skip-migration \
  'v["aborted"] and "not ready" in v["aborted"] and v["failed_requests"] == 0 and v["served_by_version"]["1.5.0"] == 0' \
  "green never ready, release stopped before the switch, 0 failed requests"

summary="$REPORT_DIR/release-test/self-test.md"
{
  echo "### Release gate self-test: $([ "$failures" -eq 0 ] && echo PASSED || echo FAILED)"
  echo
  echo "| Broken release | Outcome | Why it must be blocked |"
  echo "|---|---|---|"
  printf '%s\n' "${rows[@]}"
  echo
  for s in contract-too-early skip-migration; do
    if [ -f "$REPORT_DIR/release-test/$s/report.md" ]; then
      echo "<details><summary>Report: $s</summary>"
      echo
      cat "$REPORT_DIR/release-test/$s/report.md"
      echo "</details>"
      echo
    fi
  done
} > "$summary"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then cat "$summary" >> "$GITHUB_STEP_SUMMARY"; fi
[ "$failures" -eq 0 ] || { echo "Self-test failed: $failures scenario(s) were not blocked as expected." >&2; exit 1; }
echo "Self-test passed: both broken releases were blocked."
