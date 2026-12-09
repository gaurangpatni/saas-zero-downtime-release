from datetime import UTC, datetime

import pytest

from casewren import create_app
from casewren.releases import get_release
from casewren.store import MemoryStore, Plan

PLANS = {
    "starter": Plan("starter", "Starter", 5, 4900),
    "team": Plan("team", "Team", 25, 19900),
}


def make_store(version: str, **kwargs) -> MemoryStore:
    store = MemoryStore(release=get_release(version), plans=dict(PLANS), **kwargs)
    store.rows.append(
        {
            "slug": "alder-street-legal",
            "name": "Alder Street Legal",
            "plan_code": "team",
            "seats_used": 18,
            "created_at": datetime(2026, 3, 2, tzinfo=UTC),
        }
    )
    return store


@pytest.fixture(params=["1.4.0", "1.5.0"])
def version(request):
    return request.param


@pytest.fixture
def store(version):
    return make_store(version)


@pytest.fixture
def client(store, version):
    app = create_app(store=store, version=version, slot="test")
    return app.test_client()
