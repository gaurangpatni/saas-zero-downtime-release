#!/usr/bin/env python3
"""Final release gate for the GitHub Actions workflow.

Reads each job's result from GATE_* environment variables (success,
failure, cancelled, skipped), prints a table to stdout and to
$GITHUB_STEP_SUMMARY, and exits 1 unless every job succeeded. If the release
test verdict was downloaded, it adds the headline numbers.

    GATE_LINT=success GATE_UNIT_TESTS=success ... python3 scripts/quality_gate.py [reports_dir]
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

JOBS = [
    ("GATE_LINT", "Lint", "Ruff, ShellCheck, actionlint"),
    ("GATE_UNIT_TESTS", "Unit + integration tests", "pytest, both releases, real PostgreSQL 17"),
    ("GATE_BUILD", "Package", "casewren-1.4.0.zip and casewren-1.5.0.zip built and checked"),
    ("GATE_RELEASE_TEST", "Zero-downtime release test", "switch and switch back under load"),
    ("GATE_RELEASE_SELF_TEST", "Release gate self-test", "two broken releases must be blocked"),
    ("GATE_INFRA", "Infrastructure", "Terraform, TFLint, Checkov, pipeline YAML"),
]


def main() -> int:
    reports = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("reports")
    rows, blocked = [], []
    for env, name, what in JOBS:
        result = os.environ.get(env, "missing")
        ok = result == "success"
        rows.append(f"| {name} | {'PASS' if ok else 'BLOCKED'} ({result}) | {what} |")
        if not ok:
            blocked.append(name)

    lines = [
        f"## Release gate: {'PASSED' if not blocked else 'BLOCKED by ' + ', '.join(blocked)}",
        "",
        "| Job | Result | Checks |",
        "|---|---|---|",
        *rows,
    ]
    verdicts = sorted(reports.glob("**/release-test/release/verdict.json"))
    if verdicts:
        v = json.loads(verdicts[0].read_text(encoding="utf-8"))
        served = ", ".join(f"{k}: {n}" for k, n in v["served_by_version"].items())
        lines += [
            "",
            f"Release test: {v['requests']} requests, {v['failed_requests']} failed, "
            f"p95 {v['p95_ms']} ms, served by {served}.",
        ]
    text = "\n".join(lines) + "\n"
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(text)
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
