#!/usr/bin/env python3
"""Read-only smoke test for one Casewren instance or slot.

Used by the release test (against the preview port before the switch and
the live port after it) and by the Azure pipeline (against the staging slot,
during swap with preview, and against production after the swap).

    python3 scripts/smoke_test.py URL [--expect-version V] [--reject-version V]
                                      [--expect-slot NAME] [--wait-ready SECONDS]

Exit 0 when every check passes, 1 when one fails. Standard library only, so
it runs on any agent with Python 3.9+. It never writes data.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def fetch(url: str, timeout: float = 5.0) -> tuple[int, dict[str, str], bytes]:
    if not url.startswith(("http://", "https://")):
        raise ValueError(f"only http(s) URLs are allowed: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "casewren-smoke-test"})  # noqa: S310 (scheme checked above)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (scheme checked above)
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, {k.lower(): v for k, v in err.headers.items()}, err.read()


def wait_ready(base: str, seconds: float) -> tuple[bool, str]:
    """Poll /readyz until it answers 200 or the deadline passes."""
    deadline = time.monotonic() + seconds
    last = "no answer"
    while True:
        try:
            status, _, body = fetch(f"{base}/readyz", timeout=3)
            last = f"HTTP {status} {body[:200].decode(errors='replace').strip()}"
            if status == 200:
                return True, last
        except OSError as err:
            last = f"{type(err).__name__}: {err}"
        if time.monotonic() >= deadline:
            return False, last
        time.sleep(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", help="base URL, for example https://app-casewren-prod-staging.azurewebsites.net")
    ap.add_argument("--expect-version", help="fail unless every response says this version")
    ap.add_argument("--reject-version", help="fail if the instance runs this version (after a rollback)")
    ap.add_argument(
        "--expect-slot",
        help="fail unless X-App-Slot says this slot (during swap with preview the staging slot runs with "
        "production's sticky settings, so it reports 'production')",
    )
    ap.add_argument("--wait-ready", type=float, default=0, help="seconds to wait for /readyz first")
    args = ap.parse_args()
    base = args.url.rstrip("/")
    failures: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(f"  [{'ok' if ok else 'FAIL'}] {name}{(': ' + detail) if detail else ''}")
        if not ok:
            failures.append(name)

    print(f"Smoke test: {base}")
    if args.wait_ready:
        ok, last = wait_ready(base, args.wait_ready)
        check(f"ready within {args.wait_ready:.0f}s", ok, last)
        if not ok:
            return 1

    versions: set[str] = set()
    slots: set[str] = set()
    for path, want_type in [
        ("/healthz", "application/json"),
        ("/readyz", "application/json"),
        ("/api/v1/version", "application/json"),
        ("/api/v1/plans", "application/json"),
        ("/api/v1/workspaces?limit=5", "application/json"),
        ("/", "text/html"),
        ("/plans", "text/html"),
    ]:
        try:
            status, headers, body = fetch(base + path)
        except OSError as err:
            check(path, False, f"{type(err).__name__}: {err}")
            continue
        ctype = headers.get("content-type", "")
        check(f"GET {path}", status == 200 and ctype.startswith(want_type), f"HTTP {status}, {ctype}")
        if "x-app-version" in headers:
            versions.add(headers["x-app-version"])
        if "x-app-slot" in headers:
            slots.add(headers["x-app-slot"])
        if path.startswith("/api/v1/workspaces") and status == 200:
            items = json.loads(body).get("workspaces", [])
            # The field every released version returns; API clients rely on it.
            check("workspaces keep the 'name' field", all("name" in w for w in items), f"{len(items)} items")
        if path == "/" and status == 200:
            check("dashboard renders", b"Casewren" in body)

    check("one version answers", len(versions) == 1, ", ".join(sorted(versions)) or "no X-App-Version header")
    if args.expect_version:
        check(f"version is {args.expect_version}", versions == {args.expect_version})
    if args.expect_slot:
        check(f"slot is {args.expect_slot}", slots == {args.expect_slot}, ", ".join(sorted(slots)))
    if args.reject_version:
        check(f"version is not {args.reject_version}", args.reject_version not in versions)

    if failures:
        print(f"Smoke test FAILED: {len(failures)} check(s): {', '.join(failures)}")
        return 1
    print(f"Smoke test passed ({', '.join(sorted(versions))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
