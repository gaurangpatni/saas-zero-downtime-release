"""Release table: what each version of Casewren expects from the database.

Release 1.5.0 renames ``workspaces.name`` to ``display_name`` using
expand -> migrate -> contract, so 1.4.0 and 1.5.0 can run against the same
database at the same time (both slots share one PostgreSQL server):

    schema 0001  baseline                    1.4.0 works
    schema 0002  expand: add display_name    1.4.0 and 1.5.0 work
    schema 0003  migrate: backfill           1.4.0 and 1.5.0 work
    schema 0004  contract: drop name         only after 1.4.0 is gone for good

Blue (1.4.0) and green (1.5.0) are packaged from this one repository with a
different VERSION file (scripts/package-app.sh, docs/adr/0005). In a real
release blue is the package already running in production.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

CURRENT_VERSION = "1.5.0"


@dataclass(frozen=True)
class Release:
    version: str
    # 1.5.0 reads display_name (falling back to name for rows that the old
    # version wrote) and writes both columns, so a rollback to 1.4.0 still
    # sees every workspace name.
    reads_display_name: bool
    writes_display_name: bool
    # Columns this version's SQL touches. /readyz reports "not ready" until
    # every one of them exists, so a slot is never swapped in before its
    # migration ran.
    required_columns: tuple[tuple[str, str], ...]


_BASE_COLUMNS = (
    ("plans", "code"),
    ("plans", "name"),
    ("plans", "seat_limit"),
    ("plans", "monthly_price_cents"),
    ("workspaces", "slug"),
    ("workspaces", "name"),
    ("workspaces", "plan_code"),
    ("workspaces", "seats_used"),
    ("workspaces", "created_at"),
)

RELEASES: dict[str, Release] = {
    "1.4.0": Release(
        version="1.4.0",
        reads_display_name=False,
        writes_display_name=False,
        required_columns=_BASE_COLUMNS,
    ),
    "1.5.0": Release(
        version="1.5.0",
        reads_display_name=True,
        writes_display_name=True,
        required_columns=(*_BASE_COLUMNS, ("workspaces", "display_name")),
    ),
}


# Written by scripts/package-app.sh next to the casewren package (the app root).
VERSION_FILE = Path(__file__).resolve().parent.parent / "VERSION"


def packaged_version(path: Path = VERSION_FILE) -> str | None:
    """Version written into the deployment package, or None when running from source."""
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    return text or None


def get_release(version: str | None) -> Release:
    """Return the release for ``version`` (default: the current one)."""
    key = version or CURRENT_VERSION
    try:
        return RELEASES[key]
    except KeyError:
        known = ", ".join(sorted(RELEASES))
        raise ValueError(f"unknown APP_VERSION {key!r}; known releases: {known}") from None
