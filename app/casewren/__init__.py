"""Casewren: a team-workspace subscription product for law firms (demo app).

Configuration (environment variables):
    DATABASE_URL     PostgreSQL connection string. On Azure it is a Key Vault
                     reference, resolved by App Service.
    APP_VERSION      Release to run. When unset, the VERSION file that
                     scripts/package-app.sh writes into the package is used
                     (so the version travels with the code on a slot swap).
    SLOT_NAME        "production", "staging" or "local". A sticky slot
                     setting on Azure, so it stays with the slot on a swap.
    PUBLIC_BASE_URL  Canonical URL of this slot. Also sticky.
"""

from __future__ import annotations

import os

from flask import Flask

from .releases import get_release, packaged_version
from .store import PostgresStore, Store


def create_app(store: Store | None = None, version: str | None = None, slot: str | None = None) -> Flask:
    release = get_release(version or os.environ.get("APP_VERSION") or packaged_version())
    app = Flask(__name__)
    app.config.update(
        RELEASE=release,
        SLOT_NAME=slot or os.environ.get("SLOT_NAME", "local"),
        PUBLIC_BASE_URL=os.environ.get("PUBLIC_BASE_URL", ""),
        JSON_SORT_KEYS=False,
    )
    if store is None:
        dsn = os.environ.get("DATABASE_URL")
        if not dsn:
            raise RuntimeError("DATABASE_URL is not set")
        store = PostgresStore(dsn, release)
    app.extensions["casewren_store"] = store

    from .web import bp

    app.register_blueprint(bp)
    return app
