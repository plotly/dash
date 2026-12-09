import pytest

from dash import Dash, Input, Output, _get_app, ctx, html

TestClient = pytest.importorskip("fastapi.testclient").TestClient

BODY = {
    "output": "o.children",
    "outputs": {"id": "o", "property": "children"},
    "inputs": [{"id": "b", "property": "n_clicks", "value": 1}],
    "changedPropIds": ["b.n_clicks"],
    "state": [],
}


@pytest.fixture(autouse=True)
def _fresh_app_context():
    # Lifespan resolves the app through get_app(); a context left by an earlier
    # test would win over the app built here.
    _get_app.app_context.set(None)


def _app(desc):
    app = Dash(__name__, backend="fastapi")
    app.layout = html.Div([html.Button(id="b"), html.Div(id="o")])

    @app.callback(Output("o", "children"), Input("b", "n_clicks"))
    def f(n):
        ctx.record_timing("work", 0.012, desc)
        return str(n)

    return app


def test_fastapi_timing_from_uvicorn_child():
    # app.run starts uvicorn in a child process, which turns dev tools on
    # with first_run=False.
    app = _app("query")
    app.enable_dev_tools(debug=True, dev_tools_hot_reload=False, first_run=False)
    with TestClient(app.server) as client:
        timings = client.post("/_dash-update-component", json=BODY).headers.get_list(
            "Server-Timing"
        )
    assert timings[1] == 'work;desc="query";dur=12'
    name, dur = timings[0].split(";dur=")
    assert name == "__dash_server"
    assert 0 <= int(dur) < 10000


def test_fastapi_timing_description_outside_latin1():
    app = _app("日本")
    app.enable_dev_tools(debug=True, dev_tools_hot_reload=False)
    with TestClient(app.server) as client:
        response = client.post("/_dash-update-component", json=BODY)
    assert response.status_code == 200
    assert response.headers.get_list("Server-Timing")[1].startswith("work;desc=")
