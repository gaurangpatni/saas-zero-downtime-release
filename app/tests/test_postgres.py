"""Integration tests against a real PostgreSQL. Skipped unless
TEST_DATABASE_URL is set (CI sets it to the job's postgres service).

WARNING: the fixture drops and recreates the public schema of that database.
"""

import io
import os

import pytest

psycopg = pytest.importorskip("psycopg")

from casewren import migrate, seed  # noqa: E402
from casewren.releases import get_release  # noqa: E402
from casewren.store import PostgresStore  # noqa: E402

DSN = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def db():
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
    yield DSN


def _stores(dsn):
    return PostgresStore(dsn, get_release("1.4.0")), PostgresStore(dsn, get_release("1.5.0"))


def test_expand_migrate_keeps_blue_and_green_working_on_one_database(db):
    migrate.up(db, to=1, out=io.StringIO())
    seed.seed(db)
    blue, green = _stores(db)
    try:
        assert blue.readiness().ready
        assert green.readiness().missing_columns == ("workspaces.display_name",)

        migrate.up(db, out=io.StringIO())  # 0002 expand + 0003 backfill, not 0004
        assert blue.readiness().ready and green.readiness().ready
        assert green.readiness().schema_version == 3

        # Blue writes only `name`; green still shows it (COALESCE).
        blue.create_workspace("blue-write", "Written By Blue", "team", 3)
        assert green.get_workspace("blue-write").name == "Written By Blue"
        # Green writes both columns; after a rollback blue still shows it.
        green.create_workspace("green-write", "Written By Green", "starter", 2)
        assert blue.get_workspace("green-write").name == "Written By Green"

        # Backfilled seed rows are identical in both versions.
        assert [w.name for w in blue.list_workspaces()] == [w.name for w in green.list_workspaces()]
        assert blue.summary() == green.summary()
    finally:
        blue.close()
        green.close()


def test_idempotent_create_and_conflict(db):
    migrate.up(db, out=io.StringIO())
    seed.seed(db)
    _, green = _stores(db)
    try:
        ws, created = green.create_workspace("kestrel-law", "Kestrel Law", "starter", 2)
        again, created_again = green.create_workspace("kestrel-law", "Kestrel Law", "starter", 2)
        assert (created, created_again) == (True, False)
        assert again == ws
        with pytest.raises(Exception, match="kestrel-law"):
            green.create_workspace("kestrel-law", "Other Name", "starter", 2)
    finally:
        green.close()


def test_runner_is_idempotent_and_holds_back_contract(db):
    out = io.StringIO()
    assert migrate.up(db, out=out) == [1, 2, 3]
    assert "skipped  0004_contract_drop_name.sql (contract: needs --allow-contract)" in out.getvalue()
    assert migrate.up(db, out=io.StringIO()) == []
    status = io.StringIO()
    migrate.status(db, out=status)
    assert "pending  0004_contract_drop_name.sql (contract)" in status.getvalue()


def test_contract_too_early_breaks_the_running_versions(db):
    migrate.up(db, out=io.StringIO())
    seed.seed(db)
    migrate.up(db, allow_contract=True, out=io.StringIO())
    blue, green = _stores(db)
    try:
        assert blue.readiness().missing_columns == ("workspaces.name",)
        assert not green.readiness().ready
        with pytest.raises(psycopg.errors.UndefinedColumn):
            blue.list_workspaces()
    finally:
        blue.close()
        green.close()
