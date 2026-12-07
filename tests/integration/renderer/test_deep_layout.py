from dash import Dash, Input, Output, html


def _nested_divs(depth, leaf_id, as_list=False):
    node = html.Div(f"{leaf_id} at depth {depth}", id=leaf_id)
    for _ in range(depth):
        node = html.Div([node] if as_list else node)
    return node


def test_rdeep001_layout_and_callback_deeper_than_orjson_limit(dash_duo):
    # orjson stops at 254 nested containers, which a component tree reaches
    # at about 127 levels (85 with list children).
    app = Dash(__name__)
    app.layout = html.Div(
        [
            _nested_divs(150, "layout-leaf"),
            html.Button("load", id="btn"),
            html.Div(id="output"),
        ]
    )

    @app.callback(
        Output("output", "children"),
        Input("btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def deep_children(_):
        return _nested_divs(100, "callback-leaf", as_list=True)

    dash_duo.start_server(app)

    dash_duo.wait_for_text_to_equal("#layout-leaf", "layout-leaf at depth 150")
    dash_duo.find_element("#btn").click()
    dash_duo.wait_for_text_to_equal("#callback-leaf", "callback-leaf at depth 100")

    assert dash_duo.get_logs() == []
