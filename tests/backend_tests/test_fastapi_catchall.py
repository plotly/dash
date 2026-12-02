"""Catch-all routing is scoped to each FastAPI backend and registered once."""

import pytest

from dash import Dash, html

pytest.importorskip("fastapi")


def _make_app(title):
    app = Dash(__name__, backend="fastapi", title=title)
    app.layout = html.Div(title)
    return app


def test_fastapi_catchall_is_bound_to_its_app():
    from starlette.testclient import TestClient

    first = _make_app("First app")
    second = _make_app("Second app")

    for app in (first, second):
        with TestClient(app.server) as client:
            response = client.get("/reports")
            assert response.status_code == 200
            assert f"<title>{app.title}</title>" in response.text


def test_fastapi_catchall_is_registered_once_after_custom_routes():
    from starlette.testclient import TestClient

    app = _make_app("Reports")

    @app.server.get("/api/status")
    def status():
        return {"ok": True}

    for _ in range(2):
        with TestClient(app.server) as client:
            assert client.get("/api/status").json() == {"ok": True}
            assert client.get("/reports").status_code == 200
            catchalls = [
                route
                for route in app.server.routes
                if getattr(route, "path", "").lstrip("/") == "{path:path}"
            ]
            assert len(catchalls) == 1


def test_fastapi_catchall_retries_failed_registration(monkeypatch):
    from starlette.testclient import TestClient

    app = _make_app("Reports")

    def fail_registration(*_args, **_kwargs):
        raise RuntimeError("Could not register route")

    with monkeypatch.context() as patch:
        patch.setattr(app.backend, "add_url_rule", fail_registration)
        with TestClient(app.server) as client:
            assert client.get("/reports").status_code == 404

    with TestClient(app.server) as client:
        assert client.get("/reports").status_code == 200
