"""Unit tests for callback decorator behavior - no browser required."""
import inspect
import json

import dash
from dash import Input, Output, State, callback
from dash._utils import create_callback_id


def test_callback_returns_callable():
    """Test that callback returns a callable decorator."""
    decorator = callback(Output("output", "children"), Input("input", "value"))
    assert callable(decorator)


def test_callback_decorates_function():
    """Test that callback can decorate a function."""

    @callback(Output("output", "children"), Input("input", "value"))
    def my_callback(value):
        return f"Value: {value}"

    assert callable(my_callback)
    assert my_callback.__name__ == "my_callback"


def test_callback_signature_includes_typed_options():
    """Test that callback exposes the expected decorator keyword arguments."""
    sig = inspect.signature(callback)

    expected = {
        "background",
        "interval",
        "progress",
        "progress_default",
        "running",
        "cancel",
        "manager",
        "cache_args_to_ignore",
        "cache_ignore_triggered",
        "on_error",
        "api_endpoint",
        "optional",
        "hidden",
    }
    assert expected.issubset(set(sig.parameters))


def test_callback_with_multiple_inputs():
    """Test callback with multiple inputs."""

    @callback(
        Output("output", "children"),
        Input("input1", "value"),
        Input("input2", "value"),
    )
    def multi_input_callback(val1, val2):
        return f"{val1} + {val2}"

    assert callable(multi_input_callback)


def test_callback_with_state():
    """Test callback with State."""

    @callback(
        Output("output", "children"),
        Input("input", "value"),
        State("state", "value"),
    )
    def callback_with_state(input_val, state_val):
        return f"{input_val} - {state_val}"

    assert callable(callback_with_state)


def test_callback_with_multiple_outputs():
    """Test callback with multiple outputs."""

    @callback(
        Output("output1", "children"),
        Output("output2", "children"),
        Input("input", "value"),
    )
    def multi_output_callback(value):
        return value, f"Copy: {value}"

    assert callable(multi_output_callback)


def test_callback_preserves_docstring():
    """Test that callback preserves the wrapped function's docstring."""

    @callback(Output("output", "children"), Input("input", "value"))
    def documented_callback(value):
        """This is a documented callback."""
        return value

    assert documented_callback.__doc__ == "This is a documented callback."


def test_callback_with_prevent_initial_call():
    """Test callback with prevent_initial_call parameter."""

    @callback(
        Output("output", "children"),
        Input("input", "value"),
        prevent_initial_call=True,
    )
    def callback_no_initial(value):
        return value

    assert callable(callback_no_initial)


def test_callback_with_background_params():
    """Test that callback accepts background callback parameters."""
    decorator = callback(
        Output("output", "children"),
        Input("input", "value"),
        background=False,
        interval=1000,
    )
    assert callable(decorator)


def test_callback_module_export():
    """Test that callback is properly exported from dash module."""
    assert hasattr(dash, "callback")
    assert dash.callback is callback


def test_create_callback_id_escapes_dots_in_string_id():
    """A dot in a plain string component id is escaped with a backslash."""
    output = Output("my.component", "children")
    callback_id = create_callback_id(output, [])

    assert callback_id == "my\\.component.children"


def test_create_callback_id_escapes_dots_in_dict_id_as_json_unicode():
    """A dot in a dict id must use the JSON \\u002e escape, not \\.,
    otherwise the frontend's JSON.parse throws a SyntaxError when it
    un-escapes the id portion of the callback id string (see #3480)."""
    output = Output({"type": "my.type", "index": 1}, "children")
    callback_id = create_callback_id(output, [])

    id_part, prop_part = callback_id.rsplit(".", 1)
    assert prop_part == "children"
    # The escaped id must not contain a raw backslash-dot sequence...
    assert "\\." not in id_part
    # ...and must be valid JSON once the . escape is present verbatim.
    assert "\\u002e" in id_part
    parsed = json.loads(id_part)
    assert parsed == {"type": "my.type", "index": 1}


def test_create_callback_id_dict_id_without_dots_unaffected():
    """Dict ids with no dots in their values still round-trip through JSON."""
    output = Output({"type": "widget", "index": 2}, "value")
    callback_id = create_callback_id(output, [])

    id_part, prop_part = callback_id.rsplit(".", 1)
    assert prop_part == "value"
    assert json.loads(id_part) == {"type": "widget", "index": 2}


def test_callback_context_with_non_ascii_pattern_matching_id():
    """The renderer builds changedPropIds with JSON.stringify, which keeps
    non-ASCII characters, so the triggered input must still be found when a
    pattern-matching id value contains one."""
    app = dash.Dash(__name__)
    app.layout = dash.html.Div()
    seen = {}

    @app.callback(
        Output({"type": "out", "index": "caf\u00e9"}, "children"),
        Input({"type": "btn", "index": dash.ALL}, "n_clicks"),
    )
    def update(_):
        seen["triggered"] = dash.ctx.triggered
        seen["args_grouping"] = [
            (g["str_id"], g["triggered"]) for g in dash.ctx.args_grouping
        ]
        return "clicked"

    clicked = '{"index":"caf\u00e9","type":"btn"}'
    other = '{"index":"abc","type":"btn"}'
    out_id = {"type": "out", "index": "caf\u00e9"}
    body = {
        "output": create_callback_id(Output(out_id, "children"), []),
        "outputs": {"id": out_id, "property": "children"},
        "inputs": [
            [
                {"id": json.loads(clicked), "property": "n_clicks", "value": 2},
                {"id": json.loads(other), "property": "n_clicks", "value": 1},
            ]
        ],
        "changedPropIds": [clicked + ".n_clicks"],
        "state": [],
    }
    response = app.server.test_client().post("/_dash-update-component", json=body)

    assert response.status_code == 200
    assert seen["triggered"] == [{"prop_id": clicked + ".n_clicks", "value": 2}]
    assert seen["args_grouping"] == [(clicked, True), (other, False)]
    assert response.get_json()["response"] == {
        '{"index":"caf\u00e9","type":"out"}': {"children": "clicked"}
    }
