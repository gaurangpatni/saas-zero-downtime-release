"""Versioned SQL migrations for Casewren (plain SQL files, no ORM).

Usage (DATABASE_URL must be set):
    python -m casewren.migrate status
    python -m casewren.migrate up [--to N] [--allow-contract]

Each file in app/migrations/ is applied once, in order, in its own
transaction, and recorded in schema_migrations. A PostgreSQL advisory lock
makes a second runner (for example a retried pipeline stage) wait instead of
applying the same file twice.

Files with "_contract_" in the name drop things that the previous release
still uses. They are skipped unless --allow-contract is given, so a normal
release can only expand the schema (docs/adr/0002).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(os.environ.get("MIGRATIONS_DIR", Path(__file__).resolve().parent.parent / "migrations"))
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
_LOCK_ID = 7_310_455  # any constant; shared by every runner of this app


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path

    @property
    def is_contract(self) -> bool:
        return "_contract_" in f"_{self.name}_"


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    found = []
    for path in sorted(directory.glob("*.sql")):
        m = _NAME.match(path.name)
        if not m:
            raise ValueError(f"bad migration file name: {path.name} (want NNNN_name.sql)")
        found.append(Migration(int(m.group(1)), m.group(2), path))
    versions = [m.version for m in found]
    if versions != sorted(set(versions)):
        raise ValueError(f"duplicate or unordered migration versions: {versions}")
    return found


def _ensure_table(conn: psycopg.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version integer PRIMARY KEY,"
        " name text NOT NULL,"
        " applied_at timestamptz NOT NULL DEFAULT now())"
    )


def applied_versions(conn: psycopg.Connection) -> set[int]:
    _ensure_table(conn)
    return {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}


def plan(migrations: list[Migration], applied: set[int], to: int | None, allow_contract: bool) -> list[Migration]:
    """Pending migrations to apply, in order. Stops before a contract file
    unless allowed, so nothing after it runs out of order either."""
    pending = []
    for m in migrations:
        if m.version in applied:
            continue
        if to is not None and m.version > to:
            break
        if m.is_contract and not allow_contract:
            break
        pending.append(m)
    return pending


def up(dsn: str, to: int | None = None, allow_contract: bool = False, out=sys.stdout) -> list[int]:
    migrations = discover()
    done: list[int] = []
    with psycopg.connect(dsn, autocommit=True, connect_timeout=10) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_ID,))
        try:
            applied = applied_versions(conn)
            pending = plan(migrations, applied, to, allow_contract)
            for m in pending:
                print(f"applying {m.path.name}", file=out, flush=True)
                with conn.transaction():
                    conn.execute(m.path.read_text(encoding="utf-8"))
                    conn.execute("INSERT INTO schema_migrations (version, name) VALUES (%s, %s)", (m.version, m.name))
                done.append(m.version)
            skipped = [m for m in migrations if m.version not in applied and m not in pending]
            for m in skipped:
                reason = "contract: needs --allow-contract" if m.is_contract else "after --to"
                print(f"skipped  {m.path.name} ({reason})", file=out)
            current = max(applied | set(done), default=0)
            print(f"schema version {current:04d}", file=out)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_ID,))
    return done


def status(dsn: str, out=sys.stdout) -> None:
    with psycopg.connect(dsn, autocommit=True, connect_timeout=10) as conn:
        applied = applied_versions(conn)
    for m in discover():
        mark = "applied" if m.version in applied else "pending"
        kind = " (contract)" if m.is_contract else ""
        print(f"{mark:8} {m.path.name}{kind}", file=out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m casewren.migrate")
    sub = parser.add_subparsers(dest="command", required=True)
    p_up = sub.add_parser("up", help="apply pending migrations")
    p_up.add_argument("--to", type=int, help="stop after this version")
    p_up.add_argument("--allow-contract", action="store_true", help="also apply _contract_ migrations")
    sub.add_parser("status", help="list applied and pending migrations")
    args = parser.parse_args(argv)

    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    if args.command == "up":
        up(dsn, to=args.to, allow_contract=args.allow_contract)
    else:
        status(dsn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
