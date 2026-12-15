import datetime
import decimal
import importlib
import json
import sys
import types

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import pytest
from plotly.io.json import to_json_plotly

from dash import _json as dash_json
from dash import dcc, html
from dash._utils import to_json


@pytest.fixture(params=["orjson", "json", "orjson-no-msgspec", "json-no-msgspec"])
def engine(request, monkeypatch):
    if request.param.endswith("-no-msgspec"):
        monkeypatch.setattr("dash._json.msgspec", None)
    original = pio.json.config.default_engine
    pio.json.config.default_engine = request.param.split("-")[0]
    yield request.param
    pio.json.config.default_engine = original


VALUES = {
    "component": html.Div([html.P("a"), dcc.Graph(figure=go.Figure(go.Bar(y=[1, 2])))]),
    "figure": go.Figure(go.Scatter(x=[1, 2], y=np.array([1.5, 2.5]))),
    "trace": go.Scatter(y=np.arange(3)),
    "timestamp": pd.Timestamp("2024-01-01 12:00"),
    "timestamp_utc": pd.Timestamp("2024-01-01", tz="UTC"),
    "timestamp_ns": pd.Timestamp("2024-01-01 00:00:00.123456789"),
    "nat": pd.NaT,
    "na": pd.NA,
    "datetime_index": pd.date_range("2024", periods=3),
    "series": pd.Series([1.5, np.nan]),
    "numpy_float": np.float64(1.5),
    "numpy_int": np.int64(3),
    "noncontiguous": np.arange(10.0)[::2],
    "object_array": np.array([1, "a", None], dtype=object),
    "masked": np.ma.masked,
    "decimal": decimal.Decimal("1.5"),
    "date": datetime.date(2024, 1, 1),
    "datetimes": [datetime.datetime(2024, 1, 1, 5)],
    "nan": [float("nan"), float("inf")],
    "int_keys": {1: "a"},
    "unsafe": "</script> ",
}


@pytest.mark.parametrize("name", list(VALUES))
def test_json001_matches_plotly(engine, name):
    payload = {"multi": True, "response": {"a": {"v": VALUES[name]}}}
    assert to_json(payload) == to_json_plotly(payload)
    with_div = {"v": VALUES[name], "d": html.Div("ok")}
    assert json.loads(to_json(with_div)) == json.loads(to_json_plotly(with_div))


def test_json002_converts_only_the_values_it_cannot_take(engine, monkeypatch):
    if engine == "json-no-msgspec":
        pytest.skip("plotly walks every value")
    visited = []
    walk = pio._json.clean_to_json_compatible

    def counting(obj, **kwargs):
        visited.append(obj)
        return walk(obj, **kwargs)

    monkeypatch.setattr("plotly.io._json.clean_to_json_compatible", counting)
    monkeypatch.setattr("dash._json.clean_to_json_compatible", counting)
    points = [float(i) for i in range(10_000)]
    figure = go.Figure(go.Scatter(y=points)).to_plotly_json()
    response = {
        "multi": True,
        "response": {
            "graph": {"figure": figure},
            "status": {"children": html.Div("ok")},
            "store": {"data": pd.Timestamp("2024-01-01")},
        },
    }
    out = json.loads(to_json(response))
    assert out["response"]["graph"]["figure"]["data"][0]["y"] == points
    assert out["response"]["store"]["data"] == "2024-01-01T00:00:00"
    assert len(visited) < 10


def test_json003_datetime_series_with_nat(engine):
    # plotly's orjson path raises on this one
    series = pd.Series([pd.Timestamp("2024-01-01"), pd.NaT])
    assert json.loads(to_json({"v": series})) == {"v": ["2024-01-01T00:00:00", None]}


@pytest.mark.parametrize(
    "value",
    [object(), 1j, {(1, 2): 1}, {"a": [{(1,): 2}]}],
)
def test_json004_unserializable_raises_type_error(engine, value):
    with pytest.raises(TypeError):
        to_json({"v": value})


def test_json008_decimal_dict_key(engine):
    value = {"v": {decimal.Decimal("1.5"): 1}}
    msgspec = dash_json.msgspec
    if (
        engine == "json"
        and msgspec is not None
        and _version(msgspec.__version__) >= (0, 23)
    ):
        # msgspec 0.23 quotes Decimal keys, earlier versions write invalid JSON
        assert json.loads(to_json(value)) == {"v": {"1.5": 1}}
    else:
        with pytest.raises(TypeError):
            to_json(value)


@pytest.mark.parametrize(
    "value",
    [decimal.Decimal("NaN"), decimal.Decimal("-Infinity"), np.datetime64("NaT")],
)
def test_json005_non_finite_values_are_null(engine, value):
    if engine.startswith("orjson") and isinstance(value, np.datetime64):
        pytest.skip("orjson writes NaT, as plotly does")
    assert json.loads(to_json({"v": [value]})) == {"v": [None]}


def _version(text):
    return tuple(int(part) for part in text.split(".")[:2])


def test_json006_circular_values_raise_value_error(engine):
    if engine.startswith("orjson"):
        pytest.skip("orjson raises RecursionError, as plotly does")
    circular = []
    circular.append(circular)
    with pytest.raises(ValueError):
        to_json(circular)


def test_json007_imports_without_msgspec(monkeypatch):
    monkeypatch.setitem(sys.modules, "msgspec", None)
    monkeypatch.setattr(pio.json.config, "default_engine", "json")
    try:
        module = importlib.reload(dash_json)
        assert module.msgspec is None
        payload = {"v": VALUES["component"], "t": VALUES["timestamp"]}
        assert module.to_json(payload) == to_json_plotly(payload)
    finally:
        monkeypatch.undo()
        importlib.reload(dash_json)


@pytest.mark.parametrize(
    "x",
    [
        ["2024-01-01T00:00:00.123456001", "2024-01-01T00:00:00.123456999"],
        ["2024-01-01", "NaT"],
        ["2024-01-01", "2024-01-01T00:00:00.123456"],
    ],
    ids=["nanoseconds", "nat", "microseconds"],
)
@pytest.mark.parametrize("with_component", [False, True])
def test_json009_datetime64_arrays_keep_their_values(engine, x, with_component):
    x = np.array(x, dtype="datetime64[ns]")
    payload = {"x": x, "f": go.Figure(go.Scatter(x=x))}
    if with_component:
        payload["d"] = html.Div("ok")
    payload["s"] = x[-1]
    out = json.loads(to_json(payload))
    sent_values = [out["x"], out["f"]["data"][0]["x"]]
    if engine != "json-no-msgspec":
        # plotly's json engine writes a datetime64[ns] scalar as an integer
        sent_values.append([out["s"]])
    for sent in sent_values:
        assert pd.DatetimeIndex(pd.to_datetime(sent, format="ISO8601")).equals(
            pd.DatetimeIndex(x[-len(sent) :])
        )


def _reload_with(monkeypatch, check):
    try:
        module = importlib.reload(dash_json)
        check(module)
    finally:
        monkeypatch.undo()
        importlib.reload(dash_json)


def test_json010_plotly_before_5_15_uses_plotly(monkeypatch):
    old_plotly = types.ModuleType("plotly.io._json")
    old_plotly.__dict__.update(
        (k, v) for k, v in vars(pio._json).items() if k not in ("_safe", "_swap_orjson")
    )
    monkeypatch.setitem(sys.modules, "plotly.io._json", old_plotly)
    payload = {"v": VALUES["component"], "t": VALUES["timestamp"]}

    def check(module):
        assert module._safe is None
        assert module.to_json(payload) == to_json_plotly(payload)

    _reload_with(monkeypatch, check)


def test_json011_msgspec_before_0_17_is_not_used(monkeypatch):
    msgspec = pytest.importorskip("msgspec")
    encoder = msgspec.json.Encoder

    def old_encoder(**kwargs):
        if "decimal_format" in kwargs:
            raise TypeError("unexpected keyword argument")
        return encoder(**kwargs)

    monkeypatch.setattr(msgspec.json, "Encoder", old_encoder)
    monkeypatch.setattr(pio.json.config, "default_engine", "json")
    payload = {"v": VALUES["component"], "t": VALUES["timestamp"]}

    def check(module):
        assert module.msgspec is None
        assert module.to_json(payload) == to_json_plotly(payload)

    _reload_with(monkeypatch, check)


def test_json012_orjson_without_fragment_is_not_used(monkeypatch):
    orjson = pytest.importorskip("orjson")
    monkeypatch.delattr(orjson, "Fragment")
    monkeypatch.setattr(dash_json, "msgspec", None)
    monkeypatch.setattr(pio.json.config, "default_engine", "orjson")
    calls = []
    monkeypatch.setattr(
        dash_json, "to_json_plotly", lambda v: calls.append(v) or to_json_plotly(v)
    )
    payload = {"v": VALUES["component"]}
    assert to_json(payload) == to_json_plotly(payload)
    assert calls == [payload]
