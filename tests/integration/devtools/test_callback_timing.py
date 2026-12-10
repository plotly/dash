from time import sleep

import pytest
import requests

from dash import Dash, Output, Input, html, callback_context


@pytest.mark.parametrize(
    "backend,server_fixture",
    [
        ("flask", "dash_thread_server"),
        ("fastapi", "dash_thread_server"),
        ("quart", "dash_multi_process_server"),
    ],
)
def test_dvct001_callback_timing(request, backend, server_fixture):
    if backend != "flask":
        pytest.importorskip(backend)
    server = request.getfixturevalue(server_fixture)
    app = Dash(__name__, backend=backend)
    app.layout = html.Div()

    @app.callback(Output("x", "p"), Input("y", "q"))
    def x(y):
        callback_context.record_timing("pancakes", 1.23)
        sleep(0.5)
        return y

    werkzeug_options = (
        {"use_reloader": False, "use_debugger": True} if backend == "flask" else {}
    )
    server(app, debug=True, **werkzeug_options)

    response = requests.post(
        server.url + "/_dash-update-component",
        json={
            "output": "x.p",
            "outputs": {"id": "x", "property": "p"},
            "inputs": [{"id": "y", "property": "q", "value": 9}],
            "changedPropIds": ["y.q"],
        },
        timeout=10,
    )

    # eg 'Server-Timing': '__dash_server;dur=505, pancakes;dur=1230'
    assert "Server-Timing" in response.headers
    st = response.headers["Server-Timing"]
    times = {k: int(float(v)) for k, v in [p.split(";dur=") for p in st.split(", ")]}
    assert "__dash_server" in times
    assert 500 <= times["__dash_server"] < 10000  # 0.5 sec wait
    assert "pancakes" in times
    assert times["pancakes"] == 1230
