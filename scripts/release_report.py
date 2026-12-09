#!/usr/bin/env python3
"""Gate and report for one release-test run.

Reads, from --dir (written by scripts/release-test.sh):
    k6-points.json.gz   every request k6 made (k6 --out json)
    k6-summary.json     k6 end-of-test summary with threshold results
    timeline.tsv        epoch <TAB> event <TAB> detail, one line per step

Writes report.md and verdict.json to the same folder, appends report.md to
$GITHUB_STEP_SUMMARY when set, and exits 0 only if:
    - the release finished (no abort),
    - no request failed (k6 http_req_failed == 0),
    - p95 latency is below --p95-ms, and every k6 threshold passed,
    - both versions served customer requests.
Standard library only.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path

PHASES = [
    # (event that starts the phase, label)
    ("baseline", "Blue live (baseline)"),
    ("expand", "Expand migration under load"),
    ("green-start", "Green start, warm-up, preview check"),
    ("switch", "Switch to green, green live"),
    ("switchback", "Switch back to blue (rollback)"),
    ("release-aborted", "Release aborted, blue stays live"),
]
_TS = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)$")


def epoch(ts: str) -> float:
    m = _TS.match(ts)
    if not m:
        raise ValueError(f"unexpected timestamp {ts!r}")
    base, frac, tz = m.groups()
    tz = "+00:00" if tz == "Z" else tz
    return datetime.fromisoformat(base + tz).timestamp() + float(f"0.{frac or 0}")


def percentile(values: list[float], p: float) -> float:
    """Linear interpolation between closest ranks (as k6 does)."""
    if not values:
        return math.nan
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def load_points(path: Path) -> tuple[list[tuple[float, float]], list[tuple[float, int]], list[tuple[float, str]]]:
    durations, failed, versions = [], [], []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec.get("type") != "Point":
                continue
            name, data = rec["metric"], rec["data"]
            if name == "http_req_duration":
                durations.append((epoch(data["time"]), float(data["value"])))
            elif name == "http_req_failed":
                failed.append((epoch(data["time"]), int(data["value"])))
            elif name == "served_by_version":
                versions.append((epoch(data["time"]), data["tags"].get("version", "none")))
    return durations, failed, versions


def load_timeline(path: Path) -> list[tuple[float, str, str]]:
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            t, name, detail = (line.split("\t") + ["", ""])[:3]
            events.append((float(t), name, detail))
    return events


def fmt_ms(v: float) -> str:
    return "n/a" if math.isnan(v) else f"{v:.0f} ms" if v >= 10 else f"{v:.1f} ms"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, type=Path)
    ap.add_argument("--scenario", default="release")
    ap.add_argument("--p95-ms", type=float, default=500)
    ap.add_argument("--blue", default="1.4.0")
    ap.add_argument("--green", default="1.5.0")
    ap.add_argument("--rate", default="40")
    ap.add_argument("--abort-reason", default="")
    args = ap.parse_args()
    d: Path = args.dir

    durations, failed, versions = load_points(d / "k6-points.json.gz")
    events = load_timeline(d / "timeline.tsv")
    summary = json.loads((d / "k6-summary.json").read_text(encoding="utf-8"))

    # Phase boundaries from the timeline.
    starts = [(t, name) for t, name, _ in events if name in dict(PHASES)]
    end_t = next((t for t, name, _ in events if name == "end"), math.inf)

    def phase_of(t: float) -> str | None:
        current = starts[0][1] if starts else None  # requests just before the first event
        for st, name in starts:
            if t >= st:
                current = name
        return current if t <= end_t + 5 else None

    labels = dict(PHASES)
    rows = []
    for _, name in starts:
        ds = [v for t, v in durations if phase_of(t) == name]
        fs = sum(v for t, v in failed if phase_of(t) == name)
        vs = [v for t, v in versions if phase_of(t) == name]
        by = ", ".join(f"{ver}: {vs.count(ver)}" for ver in sorted(set(vs))) or "-"
        rows.append((labels[name], len(ds), fs, percentile(ds, 95), max(ds) if ds else math.nan, by))

    all_d = [v for _, v in durations]
    total, total_failed = len(all_d), sum(v for _, v in failed)
    p95, p99 = percentile(all_d, 95), percentile(all_d, 99)
    served = {v: [x for _, x in versions].count(v) for v in (args.blue, args.green)}

    # k6 thresholds: in the summary export, true means the threshold failed.
    thresholds = []
    for metric, body in summary.get("metrics", {}).items():
        for expr, crossed in (body.get("thresholds") or {}).items():
            thresholds.append((metric, expr, not crossed))
    for v in (args.blue, args.green):
        key = f"served_by_version{{version:{v}}}"
        if key not in summary.get("metrics", {}):  # never recorded = threshold count>0 not met
            thresholds.append((key, "count>0", False))

    def failing_checks(group: dict) -> list[str]:
        out = [f"'{n}' failed {c['fails']}x" for n, c in (group.get("checks") or {}).items() if c.get("fails")]
        for sub in (group.get("groups") or {}).values():
            out += failing_checks(sub)
        return out

    failed_checks = failing_checks(summary.get("root_group", {}))
    checks = [
        ("Release completed (no abort)", not args.abort_reason, args.abort_reason or "all steps done"),
        ("Failed requests", total_failed == 0, f"{total_failed} of {total}"),
        (f"p95 latency below {args.p95_ms:.0f} ms", p95 < args.p95_ms, fmt_ms(p95)),
        ("Both versions served customers", all(served.values()), ", ".join(f"{k}: {n}" for k, n in served.items())),
        (
            "All k6 thresholds passed",
            all(ok for *_, ok in thresholds),
            ", ".join(f"{m} {e}" for m, e, ok in thresholds if not ok) or f"{len(thresholds)} passed",
        ),
        (
            "All k6 checks passed (status, version header, API contract)",
            not failed_checks,
            "; ".join(failed_checks[:4]) or "all passed",
        ),
    ]
    passed = all(ok for _, ok, _ in checks)

    t0 = events[0][0] if events else 0
    lines = [
        f"### Release test: `{args.scenario}` - {'PASSED' if passed else 'FAILED'}",
        "",
        f"Blue {args.blue} -> green {args.green} -> back to blue, behind a local nginx that stands in for the "
        f"App Service slot swap. k6 sent {args.rate} requests/s the whole time.",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
        *[f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |" for name, ok, detail in checks],
        "",
        "| Phase | Requests | Failed | p95 | Max | Served by |",
        "|---|---:|---:|---:|---:|---|",
        *[f"| {lbl} | {n} | {f} | {fmt_ms(p)} | {fmt_ms(mx)} | {by} |" for lbl, n, f, p, mx, by in rows],
        f"| **Whole test** | **{total}** | **{total_failed}** | **{fmt_ms(p95)}** | "
        f"**{fmt_ms(max(all_d) if all_d else math.nan)}** | p99 {fmt_ms(p99)} |",
        "",
        "<details><summary>Timeline</summary>",
        "",
        "| t (s) | Step | Detail |",
        "|---:|---|---|",
        *[f"| {t - t0:.1f} | {name} | {detail.replace('|', '/')} |" for t, name, detail in events],
        "",
        "</details>",
        "",
    ]
    report = "\n".join(lines)
    (d / "report.md").write_text(report, encoding="utf-8")
    verdict = {
        "scenario": args.scenario,
        "passed": passed,
        "aborted": args.abort_reason or None,
        "requests": total,
        "failed_requests": total_failed,
        "p95_ms": None if math.isnan(p95) else round(p95, 1),
        "served_by_version": served,
        "checks": {name: ok for name, ok, _ in checks},
    }
    (d / "verdict.json").write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY") and os.environ.get("RELEASE_REPORT_TO_SUMMARY", "1") == "1":
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(report + "\n")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
