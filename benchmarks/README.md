# Dash performance benchmarks

Standalone timing benchmarks for the renderer's hot paths (initial hydration,
callbacks, wildcards, Patch). Kept out of the pytest suite on purpose - timing
is noisy, so this reports rather than flaking tests. See
[`.ai/PERFORMANCE.md`](../.ai/PERFORMANCE.md) for the full methodology,
and profiling guide.

## Setup

Run everything from a dev checkout of the repo (the benchmarks are not part
of the `dash` package). What each part needs on top of a stock venv:

```bash
npm ci && npm run build                          # every part serves the built renderer
pip install -e ".[ci,dev,testing]"               # renderer + serialization
pip install -e ".[async,fastapi,quart]" gunicorn aiohttp psutil   # load tests
pip install playwright psutil && playwright install --only-shell chromium   # swarm, local
```

The renderer benchmarks also need Chrome and a matching chromedriver, like the
integration tests. A swarm across machines also needs SSH access to hosts that
run Docker (see "Browser swarm" below).

## Quick start

```bash
npm run build                                   # production renderer bundle
python -m benchmarks.run                        # run everything, print a table
python -m benchmarks.run --scenario patch_append_nested   # just one
python -m benchmarks.run --profile wildcard_all_resolve   # CPU-profile one
```

## Layout

- `scenarios.py` - the scenarios (app + interaction + thresholds)
- `bench_app.py` - serves one scenario in its own process (production bundle)
- `run.py` - runner, CPU profiler, threshold gating, markdown report
- `baseline.json` - committed reference the CI job compares against

## Adding a scenario

Add a `build`/`drive` pair and register it in `scenarios.py`:

```python
def _build_x(params): ...        # returns a Dash app; ends its layout with READY
def _drive_x(b, params): ...     # returns {"metric_ms": <in-browser ms>}

scenario(
    name="x", description="...", params={...},
    warn_ms={"metric_ms": 500}, fail_ms={"metric_ms": 2000},
)((_build_x, _drive_x))
```

`b` is the browser helper (`b.timed`, `b.render_time`, `b.reload`, `b.state`,
`b.graph_time`). Every layout must end with the shared `READY` sentinel so the
harness can detect "fully hydrated". Then regenerate `baseline.json`.

## Streaming load test (`streaming/`)

How many browsers a server setup can stream to. Each setup (Flask on
gunicorn, FastAPI and Quart on uvicorn, 1 or 4 workers) serves
`streaming/load_app.py`, and simulated browsers (`streaming/client.py`) stream
from it while the count climbs until p95 frame latency or p95 time to the
first frame passes 1 s, or errors pass 1%. Both count: with one worker,
frames keep flowing to open streams while new ones wait seconds to start.

```bash
ulimit -n 65536
python -m benchmarks.streaming.load
python -m benchmarks.streaming.load --setup fastapi-uvicorn-w1 --browsers 100 1000
```

Workers share frames through `LocalSharedStorage` in memory, so no Redis is
needed. The server and the clients get separate CPUs (`--server-cpus`,
half the machine by default); a point where a client process hit 85% CPU is
flagged `client_bound` and ends that setup's sweep, since past that the numbers
measure the load generator.

## Callback load test (`callbacks/`)

Plain callbacks over HTTP vs websocket callbacks, by backend: Flask (HTTP
only), FastAPI and Quart (both), 1 and 4 workers. Simulated browsers click
and wait for the response; the count climbs until p95 round trip passes 1 s
or errors pass 1%. Shares its runner with the streaming test
(`loadkit.py`).

```bash
python -m benchmarks.callbacks.load
python -m benchmarks.callbacks.load --setup fastapi-uvicorn-w1-ws --browsers 100 1000
python -m benchmarks.callbacks.load --kind async --work-ms 50   # like a query
```

A websocket stays on the worker that accepted it, so with several workers
each browser's callbacks all run on one worker. `--kind sync` (default) runs
plain `def` callbacks; `--work-ms` makes each
one burn that much CPU (or `asyncio.sleep` with `--kind async`).

## Browser swarm (`swarm/`)

The simulated clients above speak the wire protocols. The swarm drives real
headless Chromium instead, many users per machine and many machines, against
a deployed app, so the numbers include the renderer, its SharedWorkers and
the browser's own connection limits. Each user clicks a plain HTTP callback,
the same callback over the websocket, or a streaming callback
(`swarm/app.py`), timed in the page from the click to the DOM update.

Serve the app where it will be tested, the way it would be deployed:

```bash
SWARM_BACKEND=fastapi \
    uvicorn benchmarks.swarm.app:server --host 0.0.0.0 --port 8050 --workers 4
```

On Flask (no websocket) pass `--scenario http,stream`.

Try the swarm on one machine first (agents as local processes, see Setup):

```bash
python -m benchmarks.swarm.run --target http://127.0.0.1:8050 --local 2 \
    --users 10 25 --ramp 10 --duration 20
```

On a cloud, build the agent image (`swarm/Dockerfile`), push it to a
registry, start N machines with Docker that can reach the app, pull the image
on each, and list them in a hosts file (one `user@host` per line). Then from
any machine with SSH access to them:

```bash
docker build -t REGISTRY/dash-swarm-agent benchmarks/swarm && docker push REGISTRY/dash-swarm-agent
python -m benchmarks.swarm.run --target http://APP:8050 --hosts hosts.txt \
    --image REGISTRY/dash-swarm-agent --users 25 50 100 --out swarm.json
```

`--users` is per machine and per step; every agent starts at the same
wall-clock time (`--lead` seconds after the command, NTP keeps cloud clocks
close enough) and reports come back over SSH. Steps stop climbing at 1%
errors or a p95 over `--max-p95` ms (whole streams excluded: they take
frames x interval by design). An agent whose machine passed 85% CPU is
reported as `AGENT-BOUND`: give it fewer users or a bigger machine, its
numbers describe the browsers, not the server. Measured on AWS at 1 s think
time with all three scenarios, a user costs about 50 MB and 1/40 of a vCPU at
the flag, but page loads slow down from about 65% CPU: plan on 25 users per
vCPU and 2 GB per vCPU (a 16 vCPU / 32 GB machine runs about 400 users).

Reports from any number of agents merge exactly (`swarm/aggregate.py`):

```bash
python -m benchmarks.swarm.aggregate reports/*.json --out swarm.json
```

### Client and server timings over time

The swarm app turns on the same `Server-Timing` hooks debug mode uses, and
records `cb` (the callback body) and `cpu` (the worker's CPU, named by host
and pid) with `callback_context.record_timing`. The agents read the header
from each request's Resource Timing entry, so every HTTP click is also split
into `http.queue` (renderer work before the request), `http.server`,
`http.network`, `http.download` and `http.render` (response to DOM update),
plus `http.callback`. `http.network` is the time to first byte minus the
server's time, so it also holds the server's own queueing before Dash sees
the request: busy workers show up there. This works against any deployment, nothing runs on the
server side.

Every `--interval` seconds (default 5) each agent reports a window: users,
actions, errors, histograms, its own CPU and the server workers' CPU.
`run.py` prints a line per window once every agent has sent it, and `--out`
keeps the merged timeline of each step. Plot it:

```bash
python -m benchmarks.swarm.timeline swarm.json --html swarm.html
```

The websocket and streaming scenarios have no per-request header, so they
keep only their end-to-end times for now. Rebuild and re-pull the agent image
after updating: an older image rejects `--interval`.

## Serialization (`serialization/`)

How long Dash takes to turn a callback response or a layout into JSON, on the
server, for one large figure: alone, next to a small value orjson cannot
serialize (`html.Div`, `pd.Timestamp`), returned as a `go.Figure` object, and
inside a layout. Runs once with orjson and once with its import blocked (issue
#4065).

```bash
python -m benchmarks.serialization.bench
python -m benchmarks.serialization.bench --case list_float+div --engine json --points 100000
```

## Publishing (`publish.py`)

`.github/workflows/benchmarks-publish.yml` measures on `dev` weekly (and on
demand). Only when the numbers moved enough to matter (a load test's capacity
changes step, a renderer median moves by over 25% and 5 ms, or a serialization
median by over 25% and 5 ms) does it open a
pull request that commits them to `results/` and the table in the repo's
`README.md`; the pull request lists what moved. `results/` holds the raw numbers
(`*-latest.json`), one summary per run (`*-history.json`), and `report.json`:
every chart as a Plotly figure and the numbers as tables, which the docs page
renders. To update them locally:

```bash
python -m benchmarks.publish \
    --renderer benchmarks/results.json --streaming benchmarks/streaming/results.json \
    --callbacks benchmarks/callbacks/results.json \
    --serialization benchmarks/serialization/results.json
```
