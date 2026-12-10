"""The app a browser swarm loads.

One page, three things to click, each measured by the agents in the browser:

- ``#http-btn`` -> ``#http-out``: a plain callback over an HTTP POST.
- ``#ws-btn`` -> ``#ws-out``: the same callback over the websocket
  (``websocket=True``; FastAPI and Quart only).
- ``#stream-btn`` -> ``#stream-out``: a streaming callback, ``SWARM_FRAMES``
  frames ``SWARM_INTERVAL`` seconds apart, the last one ending in ``done``.

``SWARM_WORK_MS`` adds that much ``asyncio.sleep`` to the plain callbacks, like
a query.

Every callback response carries a ``Server-Timing`` header, which the agents
read in the page: ``__dash_server`` (the whole request), ``cb`` (the callback
body) and ``cpu`` (this worker's CPU since its last report, described by the
worker's host and pid). Serve it the way a deployment would, for example::

    SWARM_BACKEND=fastapi \\
        uvicorn benchmarks.swarm.app:server --host 0.0.0.0 --workers 4

Workers on one machine share streams through ``LocalSharedStorage``.
``SWARM_REDIS_URL`` is only needed when the app runs on several machines or
pods, and ``SWARM_SECRET`` must be the same everywhere the app runs.
"""
import asyncio
import os
import socket
import time

from dash import (
    Dash,
    Input,
    Output,
    LocalSharedStorage,
    RedisSharedStorage,
    ctx,
    html,
)

BACKEND = os.environ.get("SWARM_BACKEND", "fastapi")
REDIS_URL = os.environ.get("SWARM_REDIS_URL")
FRAMES = int(os.environ.get("SWARM_FRAMES", "20"))
INTERVAL = float(os.environ.get("SWARM_INTERVAL", "0.1"))
WORK = float(os.environ.get("SWARM_WORK_MS", "0")) / 1000
WS = BACKEND != "flask"

app = Dash(
    __name__,
    backend=BACKEND,
    shared_storage=RedisSharedStorage(url=REDIS_URL)
    if REDIS_URL
    else LocalSharedStorage,
)
app.server.secret_key = os.environ.get("SWARM_SECRET", "swarm")
# The same hooks debug mode uses, without the rest of debug mode.
app.backend.register_timing_hooks(True)

CPU_SAMPLE_S = 1.0
_cpu = {"wall": time.monotonic(), "cpu": time.process_time(), "pct": 0.0}
WORKER = f"{socket.gethostname()}:{os.getpid()}"


def _worker_cpu_pct():
    now, cpu = time.monotonic(), time.process_time()
    elapsed = now - _cpu["wall"]
    if elapsed >= CPU_SAMPLE_S:
        _cpu["pct"] = 100 * (cpu - _cpu["cpu"]) / elapsed
        _cpu["wall"], _cpu["cpu"] = now, cpu
    return _cpu["pct"]


async def _work(timed):
    started = time.perf_counter()
    if WORK:
        await asyncio.sleep(WORK)
    if not timed:
        # Websocket callbacks have no response headers to carry timings.
        return
    ctx.record_timing("cb", time.perf_counter() - started)
    # record_timing takes seconds and reports milliseconds, so a percent
    # passes through it divided by 1000.
    ctx.record_timing("cpu", _worker_cpu_pct() / 1000, WORKER)


def _section(name):
    return html.Div(
        [
            html.Button(name, id=f"{name}-btn", n_clicks=0),
            html.Div(id=f"{name}-out"),
        ]
    )


app.layout = html.Div(
    [_section("http"), _section("ws"), _section("stream"), html.Div(id="ready")]
)


@app.callback(
    Output("http-out", "children"),
    Input("http-btn", "n_clicks"),
    prevent_initial_call=True,
)
async def http_clicked(n):
    await _work(timed=True)
    return f"clicked {n}"


if WS:

    @app.callback(
        Output("ws-out", "children"),
        Input("ws-btn", "n_clicks"),
        prevent_initial_call=True,
        websocket=True,
    )
    async def ws_clicked(n):
        await _work(timed=False)
        return f"clicked {n}"


@app.callback(
    Output("stream-out", "children"),
    Input("stream-btn", "n_clicks"),
    prevent_initial_call=True,
)
async def stream(n):
    for i in range(FRAMES):
        yield f"{n}:{i}" + (" done" if i == FRAMES - 1 else "")
        if i < FRAMES - 1:
            await asyncio.sleep(INTERVAL)


server = app.server
