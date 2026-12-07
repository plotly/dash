# Performance: benchmarks and profiling

Dash's user-visible speed lives almost entirely in the **renderer** (client-side
hydration, callback dispatch, Patch application). This doc covers the benchmark
harness that measures it and how to profile a slow scenario down to the hot
function.

## The harness (`benchmarks/`)

A standalone harness - **not** part of the pytest suite, on purpose: timing is
noisy, so it uses generous thresholds and *reports* rather than flaking the test
matrix (see "CI job" below).

| file | role |
|--|--|
| `benchmarks/scenarios.py` | the scenarios: each has a `build(params) -> Dash` app and a `drive(b, params) -> {metric: ms}` interaction, plus warn/fail thresholds |
| `benchmarks/bench_app.py` | serves one scenario as a real app in its own process (`debug=False`, i.e. the **production** `min.js` bundle) |
| `benchmarks/run.py` | the runner + CPU profiler + threshold gating + markdown report |
| `benchmarks/baseline.json` | committed reference numbers the CI job compares against |

Each scenario runs in its own `bench_app` subprocess driven by a headless
Chrome. Timings are taken with `performance.now()` **inside the page** (not
Python-side), so they measure real client work - server round-trip + patch
apply + React render - without selenium's per-poll latency. Per scenario we drop
`warmup` runs then report **median / p90 / max** plus a **growth** ratio
(late-third ÷ early-third per-op time): `~1` is flat, a large value means the
per-op cost scales with accumulated state - an O(total) smell.

### Running locally

```bash
# prerequisites: production renderer bundle must be current
npm run build            # (or: cd dash/dash-renderer && renderer build)

# all scenarios -> results.json + a printed markdown table
python -m benchmarks.run --out benchmarks/results.json

# a subset
python -m benchmarks.run --scenario patch_append_nested wildcard_all_resolve

# gate against the committed baseline (what CI runs); exit code 1 on a hard fail
python -m benchmarks.run --baseline benchmarks/baseline.json --summary-md summary.md
```

### Updating the baseline

`baseline.json` holds absolute ms, but you do **not** need to regenerate it on a
CI-class machine: the baseline-ratio gate divides out a per-run *machine scale*
(see "Machine-independent gating" below), so a baseline captured on your laptop
compares correctly against numbers measured on a slower CI runner. Regenerate it
when scenarios change or an intended optimization lands:

```bash
python -m benchmarks.run --out benchmarks/baseline.json
```

Commit the new `baseline.json` in the same PR, and say why in the message.

To capture the baseline on CI hardware instead (so the machine scale is ~1.0x
for subsequent PRs), run the **Performance Benchmarks** workflow via
`workflow_dispatch` with `regenerate_baseline` checked, on the branch you want
to refresh, right after a merge. It measures a fresh baseline on the runner and
opens a PR into that branch updating `benchmarks/baseline.json`. `dev` and
`next` each carry their own baseline: one regenerated on `dev` reaches `next`
through the forward merge, so only regenerate on `next` after a feature there
changes the numbers.

### Machine-independent gating

The same code runs ~2-4x slower on a shared CI runner than on a dev machine, and
even two `ubuntu-latest` runners vary run-to-run - so comparing raw ms against a
committed baseline flakes. To avoid that, the runner measures a fixed
**calibration scenario** (`initial_render_small`) in the same run and computes a
**machine scale** = `this-run calibration median ÷ baseline calibration median`.
The baseline-ratio check then divides each scenario's raw ratio by that scale,
so a uniformly N× slower machine reports ~1.0× (no regression) while a *genuine*
regression still shows through. The scale is printed in the summary/PR comment.

The absolute `warn_ms` / `fail_ms` ceilings in `scenarios.py` are **not** scaled
- they stay generous order-of-magnitude guards and double as the backstop for a
global slowdown that would also drag the calibration workload (and so hide
inside the scale). If a run doesn't include `initial_render_small` (e.g. a
`--scenario` subset), gating falls back to a raw-ms comparison and says so.

## CI job (`.github/workflows/benchmarks.yml`)

Runs on PRs that touch `dash/`, `benchmarks/`, or components. It builds the
production bundle, runs the harness against `baseline.json`, and:

- **hard-fails** the job only on an order-of-magnitude regression - a metric
  over its absolute `fail_ms`, or `> 2x` the baseline p90 *after normalizing out
  machine speed* (see "Machine-independent gating" above);
- **warns** (without failing) on a smaller drift - over `warn_ms`, or `> 1.3x`
  the normalized baseline - and always upserts a single sticky **PR comment**
  with the table (and the machine scale) so the numbers are visible on every run;
- uploads `results.json` + `summary.md` as artifacts.

Thresholds live per-scenario in `scenarios.py` (`warn_ms` / `fail_ms`, keyed by
metric). Keep them generous: this is a smoke alarm, not a microbenchmark.

## Load tests and published numbers

`benchmarks/streaming/` measures streaming-callback capacity per server setup
(see `benchmarks/README.md` for how to run it). Simulated browsers follow the
renderer's `StreamClient`: one downlink per browser, a long NDJSON response on
ASGI and polls with the same backoff on WSGI. Frames carry the server's
`time.time()`, so latency is measured end to end on one clock.

Pitfalls the harness guards against:

- One Python client process tops out at a few hundred browsers and then
  reports its own lag as server latency. Clients run 100 browsers per process,
  on CPUs separate from the server, and a point is flagged `client_bound` when
  a client hits 85% CPU.
- Client output goes to temp files, not pipes: a full pipe blocks the client
  forever because the runner only reads after the clients exit.
- Multi-worker setups share streams through `LocalSharedStorage` (in memory,
  one owner process per machine). With a per-process secret the workers
  reject each other's stream tokens, so the runner sets a shared secret
  (`LOAD_SECRET`). The server imports dash from the checkout
  under test (`PYTHONPATH`), not whatever is installed.

`benchmarks/callbacks/` runs the same way for plain callbacks, HTTP vs
websocket per backend; both load tests share `benchmarks/loadkit.py`.

`benchmarks/swarm/` drives real headless Chromium (Playwright) against a
deployed app, on as many machines as needed. Pitfalls it guards against:

- Timings are taken in the page (`performance.now()` from the click to the DOM
  update), so machines never need agreeing clocks; only the start is shared,
  and an agent that got its browsers up after it is flagged `late`.
- A failed reload restarts the page's click counts; the expected output text
  is derived from them, so a stale count would time out every later click.
- Steps stop when the swarm stops delivering its load (failed agents, users
  that never loaded, agents over 85% CPU), not only when the server slows.
- `page.on("websocket")` does not see sockets opened by a SharedWorker; to
  confirm a click went over the websocket, check that it made no HTTP POST.

`benchmarks/serialization/` times `dash._utils.to_json` (plotly's
`to_json_plotly`) on one large figure, alone and next to a small value orjson
cannot serialize, plus the figure inside a layout. Each engine runs in its own
process; the stdlib one blocks the orjson import, so it is a real install
without orjson, not just a config switch. See #4065.

`benchmarks/publish.py` commits results to `benchmarks/results/` (read by the
docs) and the table in `README.md`. `.github/workflows/benchmarks-publish.yml`
runs weekly and opens a pull request only when the numbers moved
significantly (`--only-significant`).

## Profiling a slow scenario

The runner can capture a **Chrome DevTools CPU profile** of a scenario and print
the hottest functions:

```bash
python -m benchmarks.run --profile wildcard_all_resolve
# -> benchmarks/profile.cpuprofile  (load in Chrome DevTools > Performance,
#    or in VS Code) + a printed "hottest functions" table
```

Profile mode serves the **dev** bundle (`dev_tools_serve_dev_bundles`, without
the rest of the dev tools) so the profile has **readable function names** -
the production bundle is minified to one-letter names. It warms up, then samples
`repeats` interactions at a 50µs sampling interval, aggregating self-time per
function by hit count.

Workflow: run the timing suite -> find a scenario with a high absolute time or
high `growth` -> `--profile` it -> read the hot functions -> the frame's
`file.dev.js:line` points straight into `dash/dash-renderer/src`.
