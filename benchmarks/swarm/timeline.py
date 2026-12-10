"""Plot a swarm run's timeline: what the clients saw next to the server.

    python -m benchmarks.swarm.timeline swarm.json --html swarm.html

Takes ``run.py --out`` (every step, on one time axis from the first step's
start) or ``aggregate.py --out``. Panels share the time axis: users, actions
per second, p95 per scenario, the median HTTP click split into phases
(stacked, so the top is the median click), and CPU of the busiest server
worker and the busiest agent.
"""
import argparse
import json
import sys

# The reference categorical palette, in slot order.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]
SCENARIOS = ("http", "ws", "stream_first")
PHASES = ("queue", "server", "network", "download", "render")


def windows(data):
    steps = data["steps"] if "steps" in data else [data]
    rows = [
        {**w, "step": s.get("users_per_agent")}
        for s in steps
        for w in s.get("timeline", [])
    ]
    if not rows:
        return []
    t0 = min(w["at"] for w in rows)
    for w in rows:
        w["x"] = round(w["at"] - t0, 3)
    return sorted(rows, key=lambda w: w["x"])


def _series(rows, value):
    """x and y for one trace, with a gap between steps."""
    xs, ys = [], []
    for i, w in enumerate(rows):
        if i and w["step"] != rows[i - 1]["step"]:
            xs.append((w["x"] + rows[i - 1]["x"]) / 2)
            ys.append(None)
        xs.append(w["x"])
        ys.append(value(w))
    return xs, ys


def _metric(name, stat):
    return lambda w: (w["metrics"].get(name) or {}).get(stat)


def figure(data):
    # pylint: disable=import-outside-toplevel
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    rows = windows(data)
    fig = make_subplots(
        rows=5,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        subplot_titles=(
            "Users",
            "Actions per second",
            "p95 per scenario (ms)",
            "Median HTTP click by phase (ms)",
            "CPU (%)",
        ),
    )

    def legend(row):
        return "legend" if row == 1 else f"legend{row}"

    def add(row, name, value, color, stacked=False, **kwargs):
        xs, ys = _series(rows, value)
        if all(y is None for y in ys):
            return
        if stacked:
            trace = go.Bar(
                x=xs,
                y=ys,
                name=name,
                # With the neighbor's, a 2px surface gap between segments.
                marker={"color": color, "line": {"width": 1, "color": "#ffffff"}},
            )
        else:
            trace = go.Scatter(
                x=xs, y=ys, name=name, line={"width": 2, "color": color}, **kwargs
            )
        trace.legend = legend(row)
        fig.add_trace(trace, row=row, col=1)

    add(1, "users", lambda w: w["users"], SERIES[0], showlegend=False)
    add(2, "actions/s", lambda w: w["actions_per_s"], SERIES[0], showlegend=False)
    for i, name in enumerate(SCENARIOS):
        add(3, name, _metric(name, "p95"), SERIES[i])
    for i, phase in enumerate(PHASES):
        add(4, phase, _metric(f"http.{phase}", "p50"), SERIES[i], stacked=True)
    add(
        5,
        "busiest server worker",
        lambda w: max(w["workers"].values()) if w["workers"] else None,
        SERIES[0],
    )
    add(5, "busiest agent", lambda w: w["agent_cpu_max_pct"], SERIES[1])
    fig.update_layout(
        height=1100,
        template="simple_white",
        hovermode="x unified",
        barmode="stack",
        bargap=0.1,
        margin={"t": 40, "r": 20, "b": 40, "l": 60},
        **{
            legend(row): {
                "y": fig.layout[f"yaxis{'' if row == 1 else row}"].domain[1],
                "yanchor": "top",
                "x": 1.01,
            }
            for row in (3, 4, 5)
        },
    )
    fig.update_xaxes(title_text="seconds since the start", row=5, col=1)
    fig.update_yaxes(rangemode="tozero", gridcolor="#efefef", showgrid=True)
    return fig


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("result")
    parser.add_argument("--html", required=True)
    args = parser.parse_args(argv)
    with open(args.result, encoding="utf-8") as f:
        data = json.load(f)
    if not windows(data):
        raise SystemExit(f"no timeline in {args.result}")
    figure(data).write_html(args.html, include_plotlyjs="cdn")
    print(args.html)
    return 0


if __name__ == "__main__":
    sys.exit(main())
