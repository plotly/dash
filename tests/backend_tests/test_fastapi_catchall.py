"""Verify the public routing behavior of the FastAPI Dash backend."""

import pytest

from dash import Dash, get_app, html

fastapi = pytest.importorskip("fastapi")
TestClient = pytest.importorskip("starlette.testclient").TestClient


def _make_app(title, **kwargs):
    app = Dash(__name__, backend="fastapi", title=title, **kwargs)
    app.layout = html.Div(title)
    return app


def _assert_index(client, path, app):
    response = client.get(path)
    assert response.status_code == 200
    assert f"<title>{app.title}</title>" in response.text


def test_independent_servers():
    first = _make_app("First")
    second = _make_app("Second")
    for app in (first, second):
        with TestClient(app.server) as client:
            _assert_index(client, "/reports", app)


def test_without_lifespan():
    app = _make_app("Reports")
    client = TestClient(app.server)
    try:
        _assert_index(client, "/reports", app)
    finally:
        client.close()


def test_repeated_lifespan_and_late_route():
    app = _make_app("Reports")
    with TestClient(app.server) as client:
        _assert_index(client, "/reports", app)

        @app.server.get("/api/status")
        async def status():
            return {"ok": True}

        assert client.get("/api/status").json() == {"ok": True}

    with TestClient(app.server) as client:
        assert client.get("/api/status").json() == {"ok": True}
        _assert_index(client, "/reports", app)


@pytest.mark.parametrize("prefix", ["/", "/app/"])
def test_mounted_app(prefix):
    parent = fastapi.FastAPI()
    child = _make_app(
        "Mounted",
        routes_pathname_prefix=prefix,
        requests_pathname_prefix="/dash" + prefix,
    )
    parent.mount("/dash", child.server)
    with TestClient(parent) as client:
        _assert_index(client, "/dash" + prefix + "reports", child)
        assert client.get("/dash" + prefix + "_dash-layout").json()["type"] == "Div"
        assert client.get("/reports").status_code == 404
        if prefix != "/":
            assert client.get("/dash/other").status_code == 404


def test_prefix_and_http_methods():
    app = _make_app("Reports", url_base_pathname="/app/")
    with TestClient(app.server) as client:
        _assert_index(client, "/app/reports", app)
        assert client.get("/other").status_code == 404
        assert client.get("/application/reports").status_code == 404
        assert client.post("/app/reports").status_code == 404
        response = client.head("/app/reports")
        assert response.status_code == 200
        assert response.content == b""
        assert int(response.headers["content-length"]) > 0


@pytest.mark.parametrize("prefixes", [("/", "/a/"), ("/a/", "/")])
def test_shared_server_prefers_longest_prefix(prefixes):
    server = fastapi.FastAPI()
    apps = {
        prefix: _make_app(f"App {prefix}", server=server, url_base_pathname=prefix)
        for prefix in prefixes
    }
    with TestClient(server) as client:
        _assert_index(client, "/reports", apps["/"])
        _assert_index(client, "/a/reports", apps["/a/"])
        _assert_index(client, "/ab/reports", apps["/"])


def test_preserves_custom_fallback_and_explicit_errors():
    from starlette.responses import PlainTextResponse

    server = fastapi.FastAPI()

    async def fallback(scope, receive, send):
        await PlainTextResponse("custom fallback", status_code=404)(
            scope, receive, send
        )

    server.router.default = fallback
    app = _make_app("Reports", server=server, url_base_pathname="/app/")

    @server.get("/app/missing")
    async def missing():
        raise fastapi.HTTPException(status_code=404, detail="missing record")

    with TestClient(server) as client:
        _assert_index(client, "/app/reports", app)
        assert client.get("/other").text == "custom fallback"
        assert client.get("/app/missing").json() == {"detail": "missing record"}
        assert client.post("/app/missing").status_code == 405


def test_deep_link_runs_host_dependencies_and_overrides():
    calls = []

    async def record():
        calls.append("dependency")

    async def override():
        calls.append("override")

    server = fastapi.FastAPI(dependencies=[fastapi.Depends(record)])
    app = _make_app("Reports", server=server)
    with TestClient(server) as client:
        _assert_index(client, "/reports", app)
        server.dependency_overrides[record] = override
        _assert_index(client, "/reports", app)
        assert calls == ["dependency", "override"]


def test_index_renders_with_its_app_context():
    class ContextDash(Dash):
        def interpolate_index(self, **kwargs):
            kwargs["title"] = get_app().title
            return super().interpolate_index(**kwargs)

    server = fastapi.FastAPI()
    first = ContextDash(__name__, server=server, backend="fastapi", title="First")
    first.layout = html.Div("First")
    _make_app("Second", server=server, url_base_pathname="/a/")
    with TestClient(server) as client:
        _assert_index(client, "/", first)
        _assert_index(client, "/reports", first)
