"""``ThreadedRunner.stop()`` must only stop threads its server owns (#2704).

Stopping a Flask test server used to inject ``SystemExit`` into every thread
created since the server started. That also killed threads which outlive a
single test: process-wide pool workers (asgiref's one-worker executor behind
async Flask views, Dash's shared stream-pump loop), threads started by test
code or fixtures. A pool whose only worker was killed never runs another job,
so a later test hangs until it times out.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from dash import Dash, html
from dash.testing.application_runners import ThreadedRunner


def _make_app():
    app = Dash(__name__)
    app.layout = html.Div("ok")
    return app


def _start(app):
    runner = ThreadedRunner(stop_timeout=3)
    runner.host = "127.0.0.1"
    runner.start(app, host="127.0.0.1")
    return runner


def test_stop_spares_threads_started_during_the_test():
    runner = _start(_make_app())
    stopped = threading.Event()
    interrupted = threading.Event()

    def bystander():
        # Poll rather than block in Event.wait(): an async exception is only
        # delivered while the thread runs Python bytecode.
        try:
            deadline = time.monotonic() + 10
            while not stopped.is_set() and time.monotonic() < deadline:
                time.sleep(0.02)
        except SystemExit:
            interrupted.set()
            raise

    thread = threading.Thread(target=bystander, daemon=True)
    thread.start()
    try:
        runner.stop()
        time.sleep(0.2)
        assert thread.is_alive(), "stop() killed a thread the server does not own"
        assert not interrupted.is_set()
    finally:
        stopped.set()
        thread.join(timeout=5)
        if runner.started:
            runner.stop()


def test_stop_spares_a_process_wide_pool_worker_created_by_a_request():
    """The pool worker is created lazily inside a request handler thread, the
    way asgiref creates the worker behind async Flask views."""
    pool = ThreadPoolExecutor(max_workers=1)
    app = _make_app()

    @app.server.route("/use-pool")
    def use_pool():
        return pool.submit(lambda: "pooled").result(timeout=5)

    runner = _start(app)
    try:
        assert requests.get(f"{runner.url}/use-pool", timeout=5).text == "pooled"
        runner.stop()

        # The next test in the session would reuse the same pool.
        assert pool.submit(lambda: "still works").result(timeout=5) == "still works"
    finally:
        if runner.started:
            runner.stop()
        pool.shutdown(wait=False)


def test_stop_still_interrupts_an_in_flight_request():
    """A request handler that never returns must not keep the server alive."""
    entered = threading.Event()
    interrupted = threading.Event()
    app = _make_app()

    @app.server.route("/hang")
    def hang():
        entered.set()
        try:
            while True:
                time.sleep(0.05)
        except SystemExit:
            interrupted.set()
            raise

    runner = _start(app)
    client = threading.Thread(
        target=lambda: requests.get(f"{runner.url}/hang", timeout=10),
        daemon=True,
    )
    client.start()
    try:
        assert entered.wait(timeout=5)
        start = time.monotonic()
        runner.stop()
        assert time.monotonic() - start < runner.stop_timeout + 2
        assert interrupted.wait(timeout=5), "the hung request handler kept running"
        assert not runner.thread.is_alive()
    finally:
        if runner.started:
            runner.stop()


def test_server_can_restart_on_the_same_runner_after_stop():
    app = _make_app()
    runner = _start(app)
    try:
        runner.stop()
        runner.start(app, host="127.0.0.1")
        assert requests.get(runner.url, timeout=5).status_code == 200
    finally:
        if runner.started:
            runner.stop()
