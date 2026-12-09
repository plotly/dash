"""One machine's share of a browser swarm: real headless Chromium users.

Each user is its own browser context (own cookies, cache and SharedWorkers,
like a separate person) in one of ``--browsers`` Chromium processes. A user
loads the page, then loops: click one of the scenarios, wait for its output,
think, click again. Timings are taken inside the page with
``performance.now()``, from just before the click to the DOM update a person
would see, so they include the renderer and need no clock agreement between
machines. Only the start time is shared (``--start-at``, wall clock; NTP is
close enough).

Scenarios (``--scenario``, picked at random per click):

- ``http``: a plain callback over HTTP, also split into phases (see
  ``http_phases``) from the request's Resource Timing entry and the
  ``Server-Timing`` header the swarm app sends.
- ``ws``: the same callback over the websocket.
- ``stream``: a streaming callback; records first frame and whole stream.

Every ``--interval`` seconds from the shared start, the agent prints that
window's histograms, counts, active users, its own CPU and the server workers'
CPU as one JSON line (``"kind": "interval"``) on stdout, so a run can be
watched while it climbs. A window holds what completed in it, ramp included.

At the end it writes one JSON report (``--out``) with mergeable histograms
for the measured window (after the ramp) and the whole timeline; combine the
swarm's reports with ``benchmarks.swarm.aggregate``. The report also carries
the agent machine's CPU during the window: past ~85% the browsers themselves
are the bottleneck and the numbers describe this machine, not the server.

Needs only ``playwright`` (with Chromium) and ``psutil``, not dash.
"""
import argparse
import asyncio
import contextlib
import json
import math
import os
import random
import socket
import sys
import time

import psutil

try:
    from .histogram import Histogram
except ImportError:
    # Run as a script inside the agent image, where there is no package.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from histogram import Histogram  # type: ignore[no-redef]

ACTION_TIMEOUT = 30
LOAD_TIMEOUT = 60
COUNTS = ("actions", "errors", "page_errors", "users_failed", "reloads")

# Click a scenario's button and resolve once its output shows the result for
# this click: "clicked <n>" for a callback, "<n>:<last> done" for a stream.
# For an HTTP callback, also return its request's timing, in ms from the click.
CLICK_AND_WAIT = """
async ([name, n]) => {
    const out = document.getElementById(name + '-out');
    const btn = document.getElementById(name + '-btn');
    const t0 = performance.now();
    const result = await new Promise((resolve) => {
        let first = null;
        const check = () => {
            const text = out.textContent;
            if (name === 'stream') {
                if (!text.startsWith(n + ':')) return;
                const now = performance.now() - t0;
                if (first === null) first = now;
                if (text.endsWith(' done')) {
                    obs.disconnect();
                    resolve({first, total: now});
                }
            } else if (text === 'clicked ' + n) {
                obs.disconnect();
                resolve({total: performance.now() - t0});
            }
        };
        const obs = new MutationObserver(check);
        obs.observe(out, {childList: true, subtree: true, characterData: true});
        btn.click();
    });
    const requestTiming = () => {
        for (const e of performance.getEntriesByType('resource')) {
            if (e.startTime < t0 || !e.name.includes('_dash-update-component')) {
                continue;
            }
            // No response timing (cross-origin without Timing-Allow-Origin).
            if (!e.responseStart) return null;
            const server = {};
            for (const s of e.serverTiming || []) {
                server[s.name] = {dur: s.duration, desc: s.description};
            }
            return {
                start: e.startTime - t0,
                ttfb: e.responseStart - t0,
                end: e.responseEnd - t0,
                server,
            };
        }
        return null;
    };
    if (name === 'http') {
        // The entry can land a task after the DOM update.
        for (let i = 0; i < 3 && !result.request; i++) {
            result.request = requestTiming();
            if (!result.request) await new Promise((r) => setTimeout(r, 0));
        }
    }
    // Keeps the buffer (250 entries by default) from filling up.
    performance.clearResourceTimings();
    return result;
}
"""


def http_phases(result):
    """Split one HTTP click into phases, in ms; None without request timing.

    - ``queue``: click to the request leaving (renderer work before fetch).
    - ``server``: the request on the server (``__dash_server``).
    - ``callback``: the callback body (``cb``, recorded by the swarm app).
    - ``network``: time to first byte minus ``server``, so the connection,
      the network and the server's own queueing before Dash sees the
      request (busy workers show up here); ``wait`` (the whole time to first
      byte) instead when the server sent no timing.
    - ``download``: first to last byte.
    - ``render``: last byte to the DOM update.
    """
    req = result.get("request")
    if not req:
        return None
    wait = req["ttfb"] - req["start"]
    phases = {
        "queue": req["start"],
        "download": req["end"] - req["ttfb"],
        "render": max(0.0, result["total"] - req["end"]),
    }
    server = req["server"].get("__dash_server")
    if server is None:
        phases["wait"] = wait
    else:
        phases["server"] = server["dur"]
        # The header carries whole milliseconds.
        phases["network"] = max(0.0, wait - server["dur"])
    if "cb" in req["server"]:
        phases["callback"] = req["server"]["cb"]["dur"]
    return phases


def worker_cpu(result):
    """(worker, CPU %) from the swarm app's ``cpu`` timing, or None."""
    cpu = (result.get("request") or {}).get("server", {}).get("cpu")
    if not cpu or not cpu.get("desc"):
        return None
    return cpu["desc"], cpu["dur"]


class Window:
    """What completed in one ``--interval`` of the run."""

    def __init__(self):
        self.hists = {}
        self.counts = dict.fromkeys(("actions", "errors"), 0)
        self.workers = {}
        # Set when the window closes; windows after the stop never are.
        self.users = None
        self.cpu_pct = None

    def to_json(self, index, start, interval):
        return {
            "window": index,
            "t": round(index * interval, 3),
            "at": start + index * interval,
            "users": self.users,
            "cpu_pct": self.cpu_pct,
            **self.counts,
            "workers": self.workers,
            "histograms": {k: h.to_json() for k, h in sorted(self.hists.items())},
        }


class Report:
    def __init__(self, start, measure_from, measure_to, interval):
        self.start = start
        self.measure_from = measure_from
        self.measure_to = measure_to
        self.interval = interval
        self.hists = {}
        self.counts = dict.fromkeys(COUNTS, 0)
        self.errors_by_kind = {}
        self.windows = {}
        self.users = 0

    def in_window(self, t):
        return self.measure_from <= t <= self.measure_to

    def window_index(self, t):
        # What completes after the stop lands in the last window.
        last = math.ceil((self.measure_to - self.start) / self.interval) - 1
        return min(max(0, math.floor((t - self.start) / self.interval)), last)

    def window(self, t=None):
        index = self.window_index(time.time() if t is None else t)
        return self.windows.setdefault(index, Window())

    def add(self, metric, ms, started):
        """One sample: in the timeline when it completes, in the measured
        histograms if it started inside the measured window."""
        self.window().hists.setdefault(metric, Histogram()).add(ms)
        if self.in_window(started):
            self.hists.setdefault(metric, Histogram()).add(ms)

    def action(self, started):
        self.window().counts["actions"] += 1
        if self.in_window(started):
            self.counts["actions"] += 1

    def error(self, kind, started=None):
        self.window().counts["errors"] += 1
        if started is None or self.in_window(started):
            self.counts["errors"] += 1
            self.errors_by_kind[kind] = self.errors_by_kind.get(kind, 0) + 1

    def worker(self, name, pct):
        workers = self.window().workers
        workers[name] = max(workers.get(name, 0), pct)

    def timeline(self):
        return [
            self.windows[i].to_json(i, self.start, self.interval)
            for i in sorted(self.windows)
        ]


class User:
    def __init__(self, browser, args, report):
        self.browser = browser
        self.args = args
        self.report = report
        self.page = None
        self.clicks = {}

    async def load(self):
        # The page restarts its click counts whether or not the load succeeds.
        self.clicks = {}
        await self.page.goto(self.args.target, timeout=LOAD_TIMEOUT * 1000)
        await self.page.wait_for_selector(
            "#ready", state="attached", timeout=LOAD_TIMEOUT * 1000
        )
        if "ws" in self.args.scenario and not await self.page.evaluate(
            "() => !!JSON.parse("
            "document.getElementById('_dash-config').textContent).websocket"
        ):
            raise RuntimeError("no websocket on this backend: drop the ws scenario")

    async def act(self, scenario):
        n = self.clicks.get(scenario, 0) + 1
        self.clicks[scenario] = n
        return await asyncio.wait_for(
            self.page.evaluate(CLICK_AND_WAIT, [scenario, n]), ACTION_TIMEOUT
        )

    async def _start(self):
        """Open this user's context and load the page; None if it failed.
        A user that never starts is counted whenever it happens: it takes its
        share of the load away from the whole run."""
        context = None
        try:
            context = await self.browser.new_context()
            self.page = await context.new_page()

            def on_page_error(_err):
                self.report.counts["page_errors"] += 1

            self.page.on("pageerror", on_page_error)
            started = time.time()
            await self.load()
            ms = (time.time() - started) * 1000
            # The first load happens during the ramp, so it is not windowed.
            for hists in (self.report.hists, self.report.window().hists):
                hists.setdefault("page_load", Histogram()).add(ms)
            return context
        except Exception:  # pylint: disable=broad-except
            self.report.counts["users_failed"] += 1
            self.report.error("page_load")
            if context is not None:
                with contextlib.suppress(Exception):
                    await context.close()
            return None

    async def _reload(self):
        """Start the page over after an error; False if that failed too."""
        self.report.counts["reloads"] += 1
        attempted = time.time()
        try:
            await self.load()
            return True
        except Exception:  # pylint: disable=broad-except
            self.report.error("reload", attempted)
            await asyncio.sleep(1)
            return False

    async def _click(self, scenario):
        """One timed click; False if it failed and the page needs a reload."""
        clicked = time.time()
        try:
            result = await self.act(scenario)
        except Exception as err:  # pylint: disable=broad-except
            kind = (
                "timeout"
                if isinstance(err, asyncio.TimeoutError)
                else type(err).__name__
            )
            self.report.error(f"{scenario}:{kind}", clicked)
            return False
        report = self.report
        report.action(clicked)
        if scenario == "stream":
            report.add("stream_first", result["first"], clicked)
            report.add("stream_total", result["total"], clicked)
            return True
        report.add(scenario, result["total"], clicked)
        for phase, ms in (http_phases(result) or {}).items():
            report.add(f"{scenario}.{phase}", ms, clicked)
        cpu = worker_cpu(result)
        if cpu:
            report.worker(*cpu)
        return True

    async def run(self, start_at, stop_at):
        await asyncio.sleep(max(0.0, start_at - time.time()))
        context = await self._start()
        if context is None:
            return
        self.report.users += 1
        loaded = True
        try:
            while time.time() < stop_at:
                if not loaded and not await self._reload():
                    continue
                # Not a security use: just varies what users click.
                scenario = random.choice(self.args.scenario)  # NOSONAR
                loaded = await self._click(scenario)
                await asyncio.sleep(random.uniform(0, 2 * self.args.think))  # NOSONAR
        finally:
            self.report.users -= 1
            with contextlib.suppress(Exception):
                await context.close()


def busy_pct(before, after):
    """Machine CPU % between two ``psutil.cpu_times()``."""
    idle = ("idle", "iowait")
    total = sum(after) - sum(before)
    if total <= 0:
        return None
    rest = sum(getattr(after, k, 0) - getattr(before, k, 0) for k in idle)
    return round(100 * (total - rest) / total)


async def _write_windows(report, stop_at, agent, cpu):
    """Print each window as it closes; collect this machine's CPU samples
    inside the measured window for the final report."""
    index = 0
    times = psutil.cpu_times()
    while True:
        closes = report.start + (index + 1) * report.interval
        await asyncio.sleep(max(0.0, closes - time.time()))
        now = psutil.cpu_times()
        window = report.windows.setdefault(index, Window())
        window.users = report.users
        window.cpu_pct = busy_pct(times, now)
        times = now
        opens = closes - report.interval
        if window.cpu_pct is not None and opens >= report.measure_from - 1e-6:
            cpu.append(window.cpu_pct)
        line = window.to_json(index, report.start, report.interval)
        print(json.dumps({"kind": "interval", "agent": agent, **line}), flush=True)
        index += 1
        if closes >= stop_at:
            return


async def main(args):
    # pylint: disable-next=import-outside-toplevel
    from playwright.async_api import async_playwright

    start = args.start_at or time.time() + 5
    measure_from = start + args.ramp
    stop_at = measure_from + args.duration
    report = Report(start, measure_from, stop_at, args.interval)
    agent = args.agent_id or socket.gethostname()
    cpu = []
    async with async_playwright() as pw:
        browsers = await asyncio.gather(
            *(
                pw.chromium.launch(
                    headless=True, args=["--disable-dev-shm-usage", "--no-sandbox"]
                )
                for _ in range(args.browsers)
            )
        )
        # Past the shared start, this agent's ramp is compressed and the swarm
        # no longer starts together; the report says by how much.
        late = max(0.0, time.time() - start)
        users = [
            User(browsers[i % len(browsers)], args, report) for i in range(args.users)
        ]
        writer = asyncio.ensure_future(_write_windows(report, stop_at, agent, cpu))
        await asyncio.gather(
            *(
                u.run(start + args.ramp * i / max(1, args.users), stop_at)
                for i, u in enumerate(users)
            )
        )
        await writer
        for browser in browsers:
            with contextlib.suppress(Exception):
                await browser.close()

    cpu.sort()
    out = {
        "agent": agent,
        "target": args.target,
        "users": args.users,
        "browsers": args.browsers,
        "scenario": args.scenario,
        "think": args.think,
        "start": start,
        "interval": args.interval,
        "window": [measure_from, stop_at],
        "duration": args.duration,
        "late_s": round(late, 2),
        "cpus": psutil.cpu_count(),
        "cpu_mean_pct": round(sum(cpu) / len(cpu)) if cpu else None,
        # p90 of the windows' samples: one spike shouldn't flag an agent.
        "cpu_p90_pct": round(cpu[int(0.9 * (len(cpu) - 1))]) if cpu else None,
        **report.counts,
        "errors_by_kind": report.errors_by_kind,
        "histograms": {k: h.to_json() for k, h in report.hists.items()},
        "timeline": report.timeline(),
    }
    return out


def write_report(out, path):
    text = json.dumps(out)
    if path == "-":
        print(text, flush=True)
    else:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    summary = {
        k: Histogram.from_json(h).summary() for k, h in out["histograms"].items()
    }
    print(
        json.dumps(
            {
                "agent": out["agent"],
                "actions": out["actions"],
                "errors": out["errors"],
                "late_s": out["late_s"],
                "cpu_p90_pct": out["cpu_p90_pct"],
                **summary,
            }
        ),
        file=sys.stderr,
    )


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--target", required=True, help="the app's URL")
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument(
        "--browsers",
        type=int,
        help="Chromium processes the users share (default: one per 10 users)",
    )
    parser.add_argument(
        "--scenario",
        default="http,ws,stream",
        type=lambda s: [x for x in s.split(",") if x],
    )
    parser.add_argument("--think", type=float, default=1.0)
    parser.add_argument(
        "--start-at",
        type=float,
        help="wall-clock start shared by the swarm (default: in 5 s)",
    )
    parser.add_argument("--ramp", type=float, default=30.0)
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument(
        "--interval", type=float, default=5.0, help="seconds per timeline window"
    )
    parser.add_argument("--agent-id")
    parser.add_argument("--out", default="-")
    args = parser.parse_args(argv)
    if args.browsers is None:
        args.browsers = max(1, math.ceil(args.users / 10))
    return args


if __name__ == "__main__":
    ARGS = parse_args()
    write_report(asyncio.run(main(ARGS)), ARGS.out)
