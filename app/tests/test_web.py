"""Pages, API and health endpoints, for both releases (blue 1.4.0, green 1.5.0)."""

from casewren import create_app
from casewren.releases import CURRENT_VERSION
from conftest import make_store


def test_every_response_carries_version_slot_and_security_headers(client, version):
    for path in ["/", "/plans", "/healthz", "/readyz", "/api/v1/workspaces", "/nope"]:
        r = client.get(path)
        assert r.headers["X-App-Version"] == version, path
        assert r.headers["X-App-Slot"] == "test", path
        assert "default-src 'none'" in r.headers["Content-Security-Policy"], path
        assert r.headers["X-Content-Type-Options"] == "nosniff", path
        assert r.headers["Cache-Control"] == "no-store", path


def test_healthz_does_not_touch_the_database(version):
    store = make_store(version, fail_reads=True)
    store.readiness = lambda: (_ for _ in ()).throw(AssertionError("healthz must not call the store"))
    r = create_app(store=store, version=version).test_client().get("/healthz")
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok", "version": version}


def test_readyz_ready_when_schema_has_every_column(client, version):
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ready"
    assert r.get_json()["version"] == version


def test_green_not_ready_before_expand_migration():
    baseline = {("plans", c) for c in ("code", "name", "seat_limit", "monthly_price_cents")} | {
        ("workspaces", c) for c in ("slug", "name", "plan_code", "seats_used", "created_at")
    }
    blue = create_app(store=make_store("1.4.0", columns=baseline, schema_version=1), version="1.4.0")
    green = create_app(store=make_store("1.5.0", columns=baseline, schema_version=1), version="1.5.0")
    assert blue.test_client().get("/readyz").status_code == 200
    r = green.test_client().get("/readyz")
    assert r.status_code == 503
    assert r.get_json()["missing_columns"] == ["workspaces.display_name"]


def test_pages_render_with_version_and_slot(client, version):
    r = client.get("/")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "Alder Street Legal" in html
    assert f"v{version}" in html and "test" in html
    assert client.get("/plans").status_code == 200
    assert client.get("/workspaces/alder-street-legal").status_code == 200
    assert client.get("/workspaces/missing").status_code == 404


def test_api_keeps_the_old_field_and_adds_the_new_one_in_1_5(client, version):
    ws = client.get("/api/v1/workspaces").get_json()["workspaces"][0]
    assert ws["name"] == "Alder Street Legal"  # 1.4.0 clients keep working
    assert ("display_name" in ws) == (version == "1.5.0")
    assert ws["plan"] == {"code": "team", "name": "Team"}


def test_create_is_idempotent_and_detects_conflicts(client):
    body = {"slug": "kestrel-law", "name": "Kestrel Law", "plan": "starter", "seats_used": 2}
    first = client.post("/api/v1/workspaces", json=body)
    again = client.post("/api/v1/workspaces", json=body)
    clash = client.post("/api/v1/workspaces", json={**body, "seats_used": 3})
    assert (first.status_code, again.status_code, clash.status_code) == (201, 200, 409)
    assert client.get("/api/v1/workspaces/kestrel-law").get_json()["name"] == "Kestrel Law"


def test_green_writes_both_columns_so_blue_can_read_after_a_rollback():
    green_store = make_store("1.5.0")
    green = create_app(store=green_store, version="1.5.0").test_client()
    r = green.post("/api/v1/workspaces", json={"slug": "wren-row", "display_name": "Wren Row LLP", "plan": "team"})
    assert r.status_code == 201
    row = green_store.rows[-1]
    assert row["name"] == row["display_name"] == "Wren Row LLP"


def test_create_validation(client):
    assert client.post("/api/v1/workspaces", data="x").status_code == 400
    bad = client.post("/api/v1/workspaces", json={"slug": "Bad Slug", "name": "", "plan": 3, "seats_used": -1})
    assert bad.status_code == 400
    assert len(bad.get_json()["details"]) == 4
    unknown = client.post("/api/v1/workspaces", json={"slug": "ok-slug", "name": "Ok", "plan": "gold"})
    assert unknown.status_code == 422


def test_database_error_returns_500_not_a_stack_trace(version):
    app = create_app(store=make_store(version, fail_reads=True), version=version)
    r = app.test_client().get("/api/v1/workspaces")
    assert r.status_code == 500
    assert r.get_json() == {"error": "internal error"}
    assert app.test_client().get("/").status_code == 500


def test_version_endpoint_and_default_release(monkeypatch):
    monkeypatch.delenv("APP_VERSION", raising=False)
    app = create_app(store=make_store(CURRENT_VERSION))
    assert app.test_client().get("/api/v1/version").get_json() == {"version": CURRENT_VERSION, "slot": "local"}
