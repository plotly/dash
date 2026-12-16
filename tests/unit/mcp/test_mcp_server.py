"""MCP server JSON-RPC message processing (``_process_mcp_message``)."""

from dash._get_app import app_context
from dash.mcp._server import _process_mcp_message
from dash.mcp.types import LATEST_PROTOCOL_VERSION

from tests.unit.mcp.conftest import _make_app, _setup_mcp

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _msg(method, params=None, request_id=1):
    d = {"jsonrpc": "2.0", "method": method, "id": request_id}
    d["params"] = params if params is not None else {}
    return d


def _mcp(app, method, params=None, request_id=1):
    with app.server.test_request_context():
        _setup_mcp(app)
        return _process_mcp_message(_msg(method, params, request_id))


def _tools_list(app):
    return _mcp(app, "tools/list")["result"]["tools"]


def _call_tool(app, tool_name, arguments=None, request_id=1):
    return _mcp(
        app, "tools/call", {"name": tool_name, "arguments": arguments or {}}, request_id
    )


def _call_tool_output(
    app, tool_name, arguments=None, component_id=None, prop="children"
):
    result = _call_tool(app, tool_name, arguments)
    structured = result["result"]["structuredContent"]
    response = structured["response"]
    if component_id is None:
        component_id = next(iter(response))
    return response[component_id][prop]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_mcps001_initialize():
    app = _make_app()
    result = _mcp(app, "initialize")

    assert result is not None
    assert result["id"] == 1
    assert result["jsonrpc"] == "2.0"
    assert result["result"]["protocolVersion"] == LATEST_PROTOCOL_VERSION
    assert "serverInfo" in result["result"]


def test_mcps002_tools_call():
    app = _make_app()
    tools = _tools_list(app)
    tool_name = next(t["name"] for t in tools if "update_output" in t["name"])

    result = _call_tool(app, tool_name, {"value": "hello"}, request_id=2)

    assert result is not None
    assert result["id"] == 2
    assert _call_tool_output(app, tool_name, {"value": "hello"}) == "echo: hello"


def test_mcps003_tools_call_unknown_tool_returns_error():
    app = _make_app()
    result = _call_tool(app, "nonexistent_tool")

    assert result is not None
    assert "error" in result
    assert result["error"]["code"] == -32601


def test_mcps004_unknown_method_returns_error():
    app = _make_app()
    result = _mcp(app, "unknown/method")

    assert result is not None
    assert "error" in result


def test_mcps005_notification_returns_none():
    app = _make_app()
    data = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    with app.server.test_request_context():
        app_context.set(app)
        result = _process_mcp_message(data)
    assert result is None


def _function_layout_app(n_callbacks):
    """An app whose layout is a function, with *n_callbacks* callbacks, and the
    list that records each time the function runs.

    ``suppress_callback_exceptions`` is what leaves ``validation_layout`` unset:
    Dash otherwise builds it once, when the layout is assigned.
    """
    from dash import Dash, Input, Output, html

    runs = []

    def layout():
        runs.append(1)
        return html.Div(
            [html.Div(id=f"in-{i}") for i in range(n_callbacks)]
            + [html.Div(id=f"out-{i}") for i in range(n_callbacks)]
        )

    app = Dash(__name__, suppress_callback_exceptions=True)
    app.layout = layout
    assert app.validation_layout is None
    for i in range(n_callbacks):

        @app.callback(
            Output(f"out-{i}", "children"),
            Input(f"in-{i}", "children"),
        )
        def _cb(value, i=i):
            return f"{i}: {value}"

    return _setup_mcp(app), runs


def test_mcps006_tools_list_resolves_a_function_layout_once():
    """tools/list must not re-run the layout function for every callback."""
    app, runs = _function_layout_app(40)
    runs.clear()
    with app.server.test_request_context():
        tools = _mcp(app, "tools/list")["result"]["tools"]
    assert len([t for t in tools if t["name"].startswith("out_")]) == 40
    assert len(runs) == 1


def test_mcps007_layout_scope_does_not_outlive_the_request():
    """A layout resolved for one request is not reused by the next."""
    app, runs = _function_layout_app(2)
    runs.clear()
    from dash._layout_utils import find_component

    with app.server.test_request_context():
        _mcp(app, "tools/list")
        before = len(runs)
        find_component("in-0")
        find_component("in-1")
    assert len(runs) == before + 2
