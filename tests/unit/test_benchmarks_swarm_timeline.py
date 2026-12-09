"""The swarm's per-click phases and its timeline, from agent to figure."""
from collections import namedtuple

from benchmarks.swarm import agent
from benchmarks.swarm.agent import Report, busy_pct, http_phases, worker_cpu
from benchmarks.swarm.aggregate import aggregate, live_line, merge_timelines
from benchmarks.swarm.histogram import Histogram
from benchmarks.swarm.run import Live
from benchmarks.swarm.timeline import _series, figure, windows


def _click(server=None, total=30.0):
    return {
        "total": total,
        "request": {"start": 3.0, "ttfb": 25.0, "end": 26.0, "server": server or {}},
    }


def test_http_phases_split_the_click():
    result = _click(
        {
            "__dash_server": {"dur": 20, "desc": ""},
            "cb": {"dur": 18, "desc": ""},
            "cpu": {"dur": 40, "desc": "host:1"},
        }
    )
    assert http_phases(result) == {
        "queue": 3.0,
        "server": 20,
        "network": 2.0,
        "download": 1.0,
        "render": 4.0,
        "callback": 18,
    }
    assert worker_cpu(result) == ("host:1", 40)


def test_http_phases_without_server_timing():
    phases = http_phases(_click(total=20.0))
    assert phases["wait"] == 22.0
    assert "server" not in phases and "network" not in phases
    # The entry can end after the DOM update is seen.
    assert phases["render"] == 0.0
    assert worker_cpu(_click()) is None
    assert http_phases({"total": 5.0}) is None
    assert http_phases({"total": 5.0, "request": None}) is None


def test_report_windows_by_completion_and_measures_by_start(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(agent.time, "time", lambda: now[0])
    report = Report(start=100.0, measure_from=110.0, measure_to=120.0, interval=5.0)
    now[0] = 111.0
    report.add("http", 12.0, started=109.0)
    report.action(109.0)
    report.error("http:timeout", 109.0)
    now[0] = 113.0
    report.add("http", 8.0, started=112.0)
    report.action(112.0)
    report.worker("host:1", 30)
    report.worker("host:1", 70)
    report.worker("host:1", 50)

    assert report.hists["http"].count == 1
    assert report.counts["actions"] == 1
    assert report.counts["errors"] == 0
    assert not report.errors_by_kind
    (window,) = report.timeline()
    assert window["window"] == 2
    assert window["t"] == 10.0
    assert window["actions"] == 2
    assert window["errors"] == 1
    assert window["workers"] == {"host:1": 70}
    assert Histogram.from_json(window["histograms"]["http"]).count == 2
    assert window["users"] is None


def test_busy_pct():
    Times = namedtuple("Times", "user system idle iowait")
    assert busy_pct(Times(10, 10, 80, 0), Times(40, 20, 120, 20)) == 40
    assert busy_pct(Times(1, 1, 1, 1), Times(1, 1, 1, 1)) is None


def _window(index, users, values, workers, cpu, start=1000.0, agent="a"):
    h = Histogram()
    for v in values:
        h.add(v)
    return {
        "agent": agent,
        "window": index,
        "t": index * 5.0,
        "at": start + index * 5.0,
        "users": users,
        "cpu_pct": cpu,
        "actions": len(values),
        "errors": 0,
        "workers": workers,
        "histograms": {"http": h.to_json()},
    }


def _report(name, timeline, start=1000.0, interval=5.0):
    return {
        "agent": name,
        "users": 10,
        "duration": 10,
        "start": start,
        "interval": interval,
        "histograms": {},
        "timeline": timeline,
    }


def test_timelines_merge_by_window():
    a = _report(
        "a",
        [
            _window(0, 5, [10, 20], {"w:1": 30}, 40),
            _window(1, 10, [30], {"w:1": 50, "w:2": 10}, 60),
        ],
    )
    b = _report(
        "b",
        [
            _window(0, 4, [40], {"w:1": 35}, 90),
            _window(1, None, [], {}, None),
        ],
    )
    first, second = aggregate([a, b])["timeline"]
    assert first["users"] == 9
    assert first["actions"] == 3
    assert first["actions_per_s"] == 0.6
    assert first["agent_cpu_max_pct"] == 90
    assert first["workers"] == {"w:1": 35}
    assert first["metrics"]["http"]["count"] == 3
    assert first["metrics"]["http"]["max"] == 40
    assert second["users"] == 10
    assert second["workers"] == {"w:1": 50, "w:2": 10}
    assert "server cpu max 50%" in live_line(second)


def test_timelines_from_different_runs_do_not_merge(capsys):
    a = _report("a", [_window(0, 1, [1], {}, 1)])
    b = _report("b", a["timeline"], start=1100.0)
    result = aggregate([a, b])
    assert result["timeline"] == []
    assert result["actions"] == 0 and result["users"] == 20
    assert "do not line up" in capsys.readouterr().err
    assert merge_timelines([a, _report("b", a["timeline"], interval=2.0)]) == []
    assert merge_timelines([{"agent": "old", "histograms": {}}]) == []


def test_late_clicks_land_in_the_last_window(monkeypatch):
    now = [130.0]
    monkeypatch.setattr(agent.time, "time", lambda: now[0])
    report = Report(start=100.0, measure_from=110.0, measure_to=122.0, interval=5.0)
    report.add("http", 5.0, started=121.0)
    assert [w["window"] for w in report.timeline()] == [4]


def test_live_prints_each_window_once_in_order(capsys):
    live = Live(["a", "b"], interval=5.0)
    live.add(_window(0, 3, [10], {}, 20, agent="a"))
    live.add(_window(1, 3, [10], {}, 20, agent="a"))
    assert capsys.readouterr().out == ""
    live.add(_window(0, 4, [12], {}, 30, agent="b"))
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and "users     7" in out[0]
    # An agent that exited no longer holds back the others; one still
    # running does, even when its lines lag behind.
    live.agent_done("a")
    assert capsys.readouterr().out == ""
    live.add(_window(1, 5, [12], {}, 30, agent="b"))
    live.add(_window(0, 5, [12], {}, 30, agent="b"))
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and "users     8" in out[0]
    live.add(_window(2, 1, [12], {}, 30, agent="b"))
    live.agent_done("b")
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and "users     1" in out[0]


def test_figure_breaks_lines_between_steps():
    def step(users, start):
        merged = aggregate(
            [
                _report(
                    "a",
                    [
                        _window(0, users, [5], {}, 10, start),
                        _window(1, users, [6], {}, 10, start),
                    ],
                    start=start,
                )
            ]
        )
        return {**merged, "users_per_agent": users}

    data = {"steps": [step(5, 1000.0), step(10, 1100.0)]}
    rows = windows(data)
    assert [w["x"] for w in rows] == [0.0, 5.0, 100.0, 105.0]
    xs, ys = _series(rows, lambda w: w["users"])
    assert ys == [5, 5, None, 10, 10]
    assert xs[2] == 52.5
    fig = figure(data)
    assert {t.name for t in fig.data} >= {"users", "http", "busiest agent"}
