"""Demo data: three plans and a few fictional customer workspaces.

Usage: DATABASE_URL=... python -m casewren.seed
Idempotent: rows that exist are left alone. Written against the baseline
schema (0001), the state production is in before release 1.5.0.
"""

from __future__ import annotations

import os
import sys

import psycopg

PLANS = [
    ("starter", "Starter", 5, 4900),
    ("team", "Team", 25, 19900),
    ("firm", "Firm", 100, 69000),
]

WORKSPACES = [
    ("alder-street-legal", "Alder Street Legal", "team", 18),
    ("marlow-claims-group", "Marlow Claims Group", "firm", 64),
    ("northgate-settlements", "Northgate Settlement Services", "team", 22),
    ("riverside-trial", "Riverside Trial Partners", "starter", 4),
    ("coastal-mediation", "Coastal Mediation Office", "starter", 3),
    ("summit-class-actions", "Summit Class Action Desk", "firm", 41),
]


def seed(dsn: str) -> None:
    with psycopg.connect(dsn, connect_timeout=10) as conn, conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO plans (code, name, seat_limit, monthly_price_cents)"
            " VALUES (%s, %s, %s, %s) ON CONFLICT (code) DO NOTHING",
            PLANS,
        )
        cur.executemany(
            "INSERT INTO workspaces (slug, name, plan_code, seats_used)"
            " VALUES (%s, %s, %s, %s) ON CONFLICT (slug) DO NOTHING",
            WORKSPACES,
        )
    print(f"seeded {len(PLANS)} plans and {len(WORKSPACES)} workspaces (existing rows kept)")


def main() -> int:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    seed(dsn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
