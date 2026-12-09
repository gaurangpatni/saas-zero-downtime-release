"""Pages, JSON API and health endpoints."""

from __future__ import annotations

import re

from flask import Blueprint, Response, abort, current_app, jsonify, render_template, request

from .releases import Release
from .store import Conflict, Store, UnknownPlan, Workspace

bp = Blueprint("casewren", __name__)

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")

# Same policy for every response. Pages use only the stylesheet in /static.
_SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; img-src 'self' data:; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


def _store() -> Store:
    return current_app.extensions["casewren_store"]


def _release() -> Release:
    return current_app.config["RELEASE"]


def _is_api() -> bool:
    return request.path.startswith("/api/")


def _ws_json(ws: Workspace) -> dict:
    body = {
        "slug": ws.slug,
        # Kept in 1.5.0 so API clients written against 1.4.0 keep working
        # during and after the release. Removed in 1.6.0.
        "name": ws.name,
        "plan": {"code": ws.plan_code, "name": ws.plan_name},
        "seats_used": ws.seats_used,
        "seat_limit": ws.seat_limit,
        "created_at": ws.created_at.isoformat(),
    }
    if _release().reads_display_name:
        body["display_name"] = ws.name
    return body


@bp.after_app_request
def _headers(resp: Response) -> Response:
    resp.headers["X-App-Version"] = _release().version
    resp.headers["X-App-Slot"] = current_app.config["SLOT_NAME"]
    for k, v in _SECURITY_HEADERS.items():
        resp.headers.setdefault(k, v)
    if not request.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.app_context_processor
def _template_globals() -> dict:
    return {
        "app_version": _release().version,
        "slot_name": current_app.config["SLOT_NAME"],
        "canonical": current_app.config["PUBLIC_BASE_URL"],
    }


@bp.app_template_filter("money")
def _money(cents: int) -> str:
    return f"${cents / 100:,.0f}"


# ---- health ---------------------------------------------------------------------


@bp.get("/healthz")
def healthz():
    """Liveness: the process answers. No database call, so a database outage
    does not make App Service restart healthy instances."""
    return jsonify(status="ok", version=_release().version)


@bp.get("/readyz")
def readyz():
    """Readiness: the database answers and has every column this version
    uses. Used by the swap warm-up, the preview check and the smoke tests."""
    r = _store().readiness()
    body = {
        "status": "ready" if r.ready else "not-ready",
        "version": _release().version,
        "schema_version": r.schema_version,
    }
    if r.missing_columns:
        body["missing_columns"] = list(r.missing_columns)
    if r.error:
        body["error"] = r.error
    return jsonify(body), 200 if r.ready else 503


# ---- pages ----------------------------------------------------------------------


@bp.get("/")
def dashboard():
    return render_template("dashboard.html", workspaces=_store().list_workspaces(limit=12), summary=_store().summary())


@bp.get("/plans")
def plans_page():
    return render_template("plans.html", plans=_store().list_plans())


@bp.get("/workspaces/<slug>")
def workspace_page(slug: str):
    ws = _store().get_workspace(slug)
    if ws is None:
        abort(404)
    return render_template("workspace.html", ws=ws)


# ---- JSON API -------------------------------------------------------------------


@bp.get("/api/v1/version")
def api_version():
    return jsonify(version=_release().version, slot=current_app.config["SLOT_NAME"])


@bp.get("/api/v1/plans")
def api_plans():
    return jsonify(
        plans=[
            {"code": p.code, "name": p.name, "seat_limit": p.seat_limit, "monthly_price_cents": p.monthly_price_cents}
            for p in _store().list_plans()
        ]
    )


@bp.get("/api/v1/workspaces")
def api_workspaces():
    limit = request.args.get("limit", default=20, type=int)
    limit = max(1, min(limit or 20, 100))
    return jsonify(workspaces=[_ws_json(w) for w in _store().list_workspaces(limit=limit)])


@bp.get("/api/v1/workspaces/<slug>")
def api_workspace(slug: str):
    ws = _store().get_workspace(slug)
    if ws is None:
        abort(404)
    return jsonify(_ws_json(ws))


@bp.post("/api/v1/workspaces")
def api_create_workspace():
    """Create a workspace. Repeating the same request returns the existing
    workspace with 200, so a client or proxy may retry it safely."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="body must be a JSON object"), 400
    slug = data.get("slug")
    # 1.5.0 accepts the new field name; both versions accept the old one.
    name = data.get("display_name") if _release().reads_display_name and "display_name" in data else data.get("name")
    plan = data.get("plan")
    seats = data.get("seats_used", 1)
    errors = []
    if not isinstance(slug, str) or not _SLUG.match(slug):
        errors.append("slug: 2-63 characters, lowercase letters, digits and hyphens")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        errors.append("name: 1-120 characters")
    if not isinstance(plan, str):
        errors.append("plan: plan code, see /api/v1/plans")
    if not isinstance(seats, int) or isinstance(seats, bool) or not 0 <= seats <= 10_000:
        errors.append("seats_used: integer 0-10000")
    if errors:
        return jsonify(error="invalid request", details=errors), 400
    try:
        ws, created = _store().create_workspace(slug, name.strip(), plan, seats)
    except UnknownPlan:
        return jsonify(error=f"unknown plan {plan!r}"), 422
    except Conflict:
        return jsonify(error=f"workspace {slug!r} exists with different values"), 409
    return jsonify(_ws_json(ws)), 201 if created else 200


# ---- errors ---------------------------------------------------------------------


@bp.app_errorhandler(404)
def _not_found(_e):
    if _is_api():
        return jsonify(error="not found"), 404
    return render_template("error.html", code=404, message="That page does not exist."), 404


@bp.app_errorhandler(500)
def _server_error(_e):
    if _is_api():
        return jsonify(error="internal error"), 500
    return render_template("error.html", code=500, message="Something went wrong on our side."), 500
