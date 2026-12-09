"""Data access. One SQL statement per operation, explicit column lists.

No SELECT *: a version must only depend on the columns it knows about, so
adding a column (the expand step) cannot change what an older version reads.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from .releases import Release


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    seat_limit: int
    monthly_price_cents: int


@dataclass(frozen=True)
class Workspace:
    slug: str
    name: str
    plan_code: str
    plan_name: str
    seats_used: int
    seat_limit: int
    monthly_price_cents: int
    created_at: datetime


@dataclass(frozen=True)
class Summary:
    workspaces: int
    seats_used: int
    monthly_revenue_cents: int


@dataclass(frozen=True)
class Readiness:
    ready: bool
    schema_version: int | None
    missing_columns: tuple[str, ...] = ()
    error: str | None = None


class Store(Protocol):
    def list_plans(self) -> list[Plan]: ...
    def list_workspaces(self, limit: int = 50) -> list[Workspace]: ...
    def summary(self) -> Summary: ...
    def get_workspace(self, slug: str) -> Workspace | None: ...
    def create_workspace(self, slug: str, name: str, plan_code: str, seats_used: int) -> tuple[Workspace, bool]: ...
    def readiness(self) -> Readiness: ...


class Conflict(Exception):
    """A workspace with this slug exists with different values."""


class UnknownPlan(Exception):
    pass


# ---- PostgreSQL ---------------------------------------------------------------


def _ws_sql(release: Release) -> str:
    name_expr = "COALESCE(w.display_name, w.name)" if release.reads_display_name else "w.name"
    return (
        f"SELECT w.slug, {name_expr}, w.plan_code, p.name, w.seats_used, p.seat_limit,"
        " p.monthly_price_cents, w.created_at"
        " FROM workspaces w JOIN plans p ON p.code = w.plan_code"
    )


class PostgresStore:
    """psycopg 3 with a small connection pool, opened on first use so each
    Gunicorn worker gets its own pool after the fork."""

    def __init__(self, dsn: str, release: Release, pool_size: int = 4):
        self._dsn = dsn
        self._release = release
        self._pool_size = pool_size
        self._pool = None
        self._lock = threading.Lock()

    def _get_pool(self):
        if self._pool is None:
            with self._lock:
                if self._pool is None:
                    from psycopg_pool import ConnectionPool

                    self._pool = ConnectionPool(
                        self._dsn,
                        min_size=1,
                        max_size=self._pool_size,
                        timeout=5,
                        open=True,
                        check=ConnectionPool.check_connection,
                        kwargs={"connect_timeout": 3, "options": "-c statement_timeout=5000"},
                    )
        return self._pool

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()

    def list_plans(self) -> list[Plan]:
        with self._get_pool().connection() as conn:
            rows = conn.execute(
                "SELECT code, name, seat_limit, monthly_price_cents FROM plans ORDER BY monthly_price_cents"
            ).fetchall()
        return [Plan(*r) for r in rows]

    def list_workspaces(self, limit: int = 50) -> list[Workspace]:
        sql = _ws_sql(self._release) + " ORDER BY w.created_at DESC, w.id DESC LIMIT %s"
        with self._get_pool().connection() as conn:
            rows = conn.execute(sql, (limit,)).fetchall()
        return [Workspace(*r) for r in rows]

    def summary(self) -> Summary:
        with self._get_pool().connection() as conn:
            row = conn.execute(
                "SELECT count(*), COALESCE(sum(w.seats_used), 0), COALESCE(sum(p.monthly_price_cents), 0)"
                " FROM workspaces w JOIN plans p ON p.code = w.plan_code"
            ).fetchone()
        return Summary(*(int(v) for v in row))

    def get_workspace(self, slug: str) -> Workspace | None:
        sql = _ws_sql(self._release) + " WHERE w.slug = %s"
        with self._get_pool().connection() as conn:
            row = conn.execute(sql, (slug,)).fetchone()
        return Workspace(*row) if row else None

    def create_workspace(self, slug: str, name: str, plan_code: str, seats_used: int) -> tuple[Workspace, bool]:
        """Insert, or return the existing row if the same request was already
        applied (a retried POST). Different values for an existing slug are a
        conflict."""
        if self._release.writes_display_name:
            sql = (
                "INSERT INTO workspaces (slug, name, display_name, plan_code, seats_used)"
                " SELECT %(slug)s, %(name)s, %(name)s, code, %(seats)s FROM plans WHERE code = %(plan)s"
                " ON CONFLICT (slug) DO NOTHING RETURNING slug"
            )
        else:
            sql = (
                "INSERT INTO workspaces (slug, name, plan_code, seats_used)"
                " SELECT %(slug)s, %(name)s, code, %(seats)s FROM plans WHERE code = %(plan)s"
                " ON CONFLICT (slug) DO NOTHING RETURNING slug"
            )
        params = {"slug": slug, "name": name, "plan": plan_code, "seats": seats_used}
        with self._get_pool().connection() as conn, conn.transaction():
            inserted = conn.execute(sql, params).fetchone()
            row = conn.execute(_ws_sql(self._release) + " WHERE w.slug = %s", (slug,)).fetchone()
        if row is None:
            raise UnknownPlan(plan_code)
        ws = Workspace(*row)
        if inserted is None and (ws.name, ws.plan_code, ws.seats_used) != (name, plan_code, seats_used):
            raise Conflict(slug)
        return ws, inserted is not None

    def readiness(self) -> Readiness:
        try:
            with self._get_pool().connection(timeout=2) as conn:
                version = conn.execute("SELECT max(version) FROM schema_migrations").fetchone()[0]
                present = set(
                    conn.execute(
                        "SELECT table_name, column_name FROM information_schema.columns"
                        " WHERE table_schema = current_schema()"
                    ).fetchall()
                )
        except Exception as exc:  # any database problem means "do not send traffic here"
            return Readiness(False, None, error=type(exc).__name__)
        missing = tuple(f"{t}.{c}" for t, c in self._release.required_columns if (t, c) not in present)
        return Readiness(not missing, version, missing)


# ---- in-memory (unit tests and local UI work) ------------------------------------


@dataclass
class MemoryStore:
    release: Release
    plans: dict[str, Plan] = field(default_factory=dict)
    rows: list[dict] = field(default_factory=list)
    schema_version: int = 3
    columns: set[tuple[str, str]] | None = None
    fail_reads: bool = False

    def _ws(self, r: dict) -> Workspace:
        p = self.plans[r["plan_code"]]
        name = (r.get("display_name") or r["name"]) if self.release.reads_display_name else r["name"]
        return Workspace(
            r["slug"], name, p.code, p.name, r["seats_used"], p.seat_limit, p.monthly_price_cents, r["created_at"]
        )

    def list_plans(self) -> list[Plan]:
        return sorted(self.plans.values(), key=lambda p: p.monthly_price_cents)

    def list_workspaces(self, limit: int = 50) -> list[Workspace]:
        if self.fail_reads:
            raise RuntimeError("simulated database error")
        return [self._ws(r) for r in reversed(self.rows)][:limit]

    def summary(self) -> Summary:
        return Summary(
            len(self.rows),
            sum(r["seats_used"] for r in self.rows),
            sum(self.plans[r["plan_code"]].monthly_price_cents for r in self.rows),
        )

    def get_workspace(self, slug: str) -> Workspace | None:
        return next((self._ws(r) for r in self.rows if r["slug"] == slug), None)

    def create_workspace(self, slug: str, name: str, plan_code: str, seats_used: int) -> tuple[Workspace, bool]:
        if plan_code not in self.plans:
            raise UnknownPlan(plan_code)
        existing = self.get_workspace(slug)
        if existing:
            if (existing.name, existing.plan_code, existing.seats_used) != (name, plan_code, seats_used):
                raise Conflict(slug)
            return existing, False
        row = {
            "slug": slug,
            "name": name,
            "plan_code": plan_code,
            "seats_used": seats_used,
            "created_at": datetime.now(UTC),
        }
        if self.release.writes_display_name:
            row["display_name"] = name
        self.rows.append(row)
        return self._ws(row), True

    def readiness(self) -> Readiness:
        if self.columns is None:
            return Readiness(True, self.schema_version)
        missing = tuple(f"{t}.{c}" for t, c in self.release.required_columns if (t, c) not in self.columns)
        return Readiness(not missing, self.schema_version, missing)
