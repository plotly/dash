from multiprocessing import Lock
from dash import Dash, Input, Output, dcc, html
from dash.testing.wait import until
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys


def test_slsl001_always_visible_slider(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            dcc.Slider(
                id="slider",
                min=0,
                max=20,
                step=1,
                value=5,
                tooltip={"always_visible": True},
            ),
            html.Div(id="out"),
        ]
    )

    @app.callback(Output("out", "children"), [Input("slider", "value")])
    def update_output(value):
        return f"You have selected {value}"

    dash_dcc.start_server(app)
    dash_dcc.driver.set_window_size(800, 600)
    dash_dcc.wait_for_text_to_equal("#out", "You have selected 5")

    slider = dash_dcc.find_element("#slider")
    dash_dcc.click_at_coord_fractions(slider, 0.5, 0.25)
    dash_dcc.wait_for_text_to_equal("#out", "You have selected 11")
    dash_dcc.click_at_coord_fractions(slider, 0.75, 0.25)
    dash_dcc.wait_for_text_to_equal("#out", "You have selected 16")

    assert dash_dcc.get_logs() == []


def test_slsl002_always_visible_rangeslider(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        style={"width": "400px"},
        children=[
            dcc.RangeSlider(
                id="rangeslider",
                min=0,
                max=20,
                step=1,
                value=[5, 15],
                tooltip={"always_visible": True},
            ),
            html.Div(id="out"),
        ],
    )

    @app.callback(Output("out", "children"), [Input("rangeslider", "value")])
    def update_output(rng):
        return f"You have selected {rng[0]}-{rng[1]}"

    dash_dcc.start_server(app)
    dash_dcc.wait_for_text_to_equal("#out", "You have selected 5-15")

    slider = dash_dcc.find_element("#rangeslider")
    dash_dcc.click_at_coord_fractions(slider, 0.2, 0.25)
    dash_dcc.wait_for_text_to_equal("#out", "You have selected 2-15")
    dash_dcc.click_at_coord_fractions(slider, 0.51, 0.25)
    dash_dcc.wait_for_text_to_equal("#out", "You have selected 2-10")

    assert dash_dcc.get_logs() == []


def test_slsl003_out_of_range_marks_slider(dash_dcc):

    app = Dash(__name__)
    app.layout = html.Div(
        [dcc.Slider(min=0, max=5, marks={i: f"Label {i}" for i in range(-1, 10)})]
    )

    dash_dcc.start_server(app)

    assert len(dash_dcc.find_elements(".dash-slider-mark")) == 6

    assert dash_dcc.get_logs() == []


def test_slsl004_out_of_range_marks_rangeslider(dash_dcc):

    app = Dash(__name__)
    app.layout = html.Div(
        [dcc.RangeSlider(min=0, max=5, marks={i: f"Label {i}" for i in range(-1, 10)})]
    )

    dash_dcc.start_server(app)

    assert len(dash_dcc.find_elements(".dash-slider-mark")) == 6

    assert dash_dcc.get_logs() == []


def test_slsl005_slider_tooltip(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Div(
                [
                    html.Div(
                        dcc.Slider(
                            min=0,
                            max=100,
                            value=65,
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100),
                    ),
                    html.Div(
                        dcc.Slider(
                            min=0,
                            max=100,
                            value=65,
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100),
                    ),
                    html.Div(
                        dcc.Slider(
                            min=0,
                            max=100,
                            value=65,
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100),
                    ),
                    html.Div(
                        dcc.Slider(
                            min=0,
                            max=100,
                            value=65,
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100),
                    ),
                    html.Div(
                        dcc.Slider(
                            id="test-slider",
                            min=0,
                            max=100,
                            value=65,
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100),
                    ),
                ],
                style=dict(maxHeight=300, overflowX="scroll", width=400),
            )
        ]
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_element("#test-slider")
    dash_dcc.percy_snapshot(
        "slider-make sure tooltips are only visible if parent slider is visible"
    )

    assert dash_dcc.get_logs() == []


def test_slsl006_rangeslider_tooltip(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Div(
                [
                    html.Div(
                        dcc.RangeSlider(
                            min=0,
                            max=100,
                            value=[0, 65],
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100, marginTop=25),
                    ),
                    html.Div(
                        dcc.RangeSlider(
                            min=0,
                            max=100,
                            value=[0, 65],
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100),
                    ),
                    html.Div(
                        dcc.RangeSlider(
                            min=0,
                            max=100,
                            value=[0, 65],
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100),
                    ),
                    html.Div(
                        dcc.RangeSlider(
                            min=0,
                            max=100,
                            value=[0, 65],
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100),
                    ),
                    html.Div(
                        dcc.RangeSlider(
                            id="test-slider",
                            min=0,
                            max=100,
                            value=[0, 65],
                            tooltip={"always_visible": True, "placement": "top"},
                        ),
                        style=dict(height=100),
                    ),
                ],
                style=dict(
                    maxHeight=300,
                    overflowX="scroll",
                    backgroundColor="#edf9f7",
                    width=400,
                ),
            )
        ]
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_element("#test-slider")
    dash_dcc.percy_snapshot("slsl006- dcc.RangeSlider tooltip position")


def test_slsl007_drag_value_slider(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            dcc.Slider(
                id="slider",
                min=0,
                max=20,
                step=1,
                value=5,
                tooltip={"always_visible": True},
            ),
            html.Div(id="out-value"),
            html.Div(id="out-drag-value"),
        ]
    )

    @app.callback(Output("out-drag-value", "children"), [Input("slider", "drag_value")])
    def update_output1(value):
        return f"You have dragged {value}"

    @app.callback(Output("out-value", "children"), [Input("slider", "value")])
    def update_output2(value):
        return f"You have selected {value}"

    dash_dcc.start_server(app)
    dash_dcc.driver.set_window_size(800, 600)
    slider = dash_dcc.find_element("#slider")

    dash_dcc.wait_for_text_to_equal("#out-value", "You have selected 5")
    dash_dcc.wait_for_text_to_equal("#out-drag-value", "You have dragged 5")

    dash_dcc.click_and_hold_at_coord_fractions(slider, 0.25, 0.25)
    dash_dcc.move_to_coord_fractions(slider, 0.75, 0.25)
    dash_dcc.wait_for_text_to_equal("#out-drag-value", "You have dragged 16")
    dash_dcc.move_to_coord_fractions(slider, 0.5, 0.25)
    dash_dcc.wait_for_text_to_equal("#out-drag-value", "You have dragged 11")
    dash_dcc.wait_for_text_to_equal("#out-value", "You have selected 5")
    dash_dcc.release()
    dash_dcc.wait_for_text_to_equal("#out-value", "You have selected 11")

    assert dash_dcc.get_logs() == []


def test_slsl008_drag_value_rangeslider(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            dcc.RangeSlider(
                id="slider",
                min=0,
                max=20,
                step=1,
                value=(5, 15),
                tooltip={"always_visible": True},
            ),
            html.Div(id="out-value"),
            html.Div(id="out-drag-value"),
        ]
    )

    @app.callback(Output("out-drag-value", "children"), [Input("slider", "drag_value")])
    def update_output1(value):
        value = value or (None, None)
        return f"You have dragged {value[0]}-{value[1]}"

    @app.callback(Output("out-value", "children"), [Input("slider", "value")])
    def update_output2(value):
        return f"You have selected {value[0]}-{value[1]}"

    dash_dcc.start_server(app)
    slider = dash_dcc.find_element("#slider")

    dash_dcc.wait_for_text_to_equal("#out-value", "You have selected 5-15")
    dash_dcc.wait_for_text_to_equal("#out-drag-value", "You have dragged 5-15")

    dash_dcc.click_and_hold_at_coord_fractions(slider, 0.25, 0.25)
    dash_dcc.move_to_coord_fractions(slider, 0.5, 0.25)
    dash_dcc.wait_for_text_to_equal("#out-drag-value", "You have dragged 10-15")
    dash_dcc.wait_for_text_to_equal("#out-value", "You have selected 5-15")
    dash_dcc.release()
    dash_dcc.wait_for_text_to_equal("#out-value", "You have selected 10-15")

    assert dash_dcc.get_logs() == []


def test_slsl009_loading_state(dash_dcc):
    lock = Lock()

    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Button(id="test-btn"),
            html.Label(id="test-div", children=["Horizontal Slider"]),
            dcc.Slider(
                id="horizontal-slider",
                min=0,
                max=9,
                marks={i: f"Label {i}" if i == 1 else str(i) for i in range(1, 6)},
                value=5,
            ),
        ]
    )

    @app.callback(Output("horizontal-slider", "value"), [Input("test-btn", "n_clicks")])
    def user_delayed_value(n_clicks):
        with lock:
            return 5

    with lock:
        dash_dcc.start_server(app)
        dash_dcc.wait_for_element('#horizontal-slider[data-dash-is-loading="true"]')

    dash_dcc.wait_for_element('#horizontal-slider:not([data-dash-is-loading="true"])')

    with lock:
        dash_dcc.wait_for_element("#test-btn").click()
        dash_dcc.wait_for_element('#horizontal-slider[data-dash-is-loading="true"]')

    dash_dcc.wait_for_element('#horizontal-slider:not([data-dash-is-loading="true"])')
    assert dash_dcc.get_logs() == []


def test_slsl010_range_loading_state(dash_dcc):
    lock = Lock()

    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Button(id="test-btn"),
            html.Label(id="test-div", children=["Horizontal Range Slider"]),
            dcc.RangeSlider(
                id="horizontal-range-slider",
                min=0,
                max=9,
                marks={i: f"Label {i}" if i == 1 else str(i) for i in range(1, 6)},
                value=[4, 6],
            ),
        ]
    )

    @app.callback(
        Output("horizontal-range-slider", "value"), [Input("test-btn", "n_clicks")]
    )
    def delayed_value(children):
        with lock:
            return [4, 6]

    with lock:
        dash_dcc.start_server(app)
        dash_dcc.wait_for_element(
            '#horizontal-range-slider[data-dash-is-loading="true"]'
        )

    dash_dcc.wait_for_element(
        '#horizontal-range-slider:not([data-dash-is-loading="true"])'
    )

    with lock:
        dash_dcc.wait_for_element("#test-btn").click()
        dash_dcc.wait_for_element(
            '#horizontal-range-slider[data-dash-is-loading="true"]'
        )

    dash_dcc.wait_for_element(
        '#horizontal-range-slider:not([data-dash-is-loading="true"])'
    )
    assert dash_dcc.get_logs() == []


def test_slsl011_horizontal_slider(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Label("Horizontal Slider"),
            dcc.Slider(
                id="horizontal-slider",
                min=0,
                max=9,
                marks={i: f"Label {i}" if i == 1 else str(i) for i in range(1, 6)},
                value=5,
            ),
        ]
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_element("#horizontal-slider")
    dash_dcc.percy_snapshot("horizontal slider")

    dash_dcc.wait_for_element('#horizontal-slider [role="slider"]').click()
    assert dash_dcc.get_logs() == []


def test_slsl012_vertical_slider(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Label("Vertical Slider"),
            dcc.Slider(
                id="vertical-slider",
                min=0,
                max=9,
                marks={i: f"Label {i}" if i == 1 else str(i) for i in range(1, 6)},
                value=5,
                vertical=True,
            ),
        ],
        style={"height": "500px"},
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_element("#vertical-slider")
    dash_dcc.percy_snapshot("vertical slider")

    dash_dcc.wait_for_element('#vertical-slider [role="slider"]').click()
    assert dash_dcc.get_logs() == []


def test_slsl013_horizontal_range_slider(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Label("Horizontal Range Slider"),
            dcc.RangeSlider(
                id="horizontal-range-slider",
                min=0,
                max=9,
                marks={i: f"Label {i}" if i == 1 else str(i) for i in range(1, 6)},
                value=[4, 6],
            ),
        ]
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_element("#horizontal-range-slider")
    dash_dcc.percy_snapshot("horizontal range slider")

    dash_dcc.wait_for_element("#horizontal-range-slider .dash-slider-thumb-1").click()
    dash_dcc.wait_for_element("#horizontal-range-slider .dash-slider-thumb-2").click()
    assert dash_dcc.get_logs() == []


def test_slsl014_vertical_range_slider(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Label("Vertical Range Slider"),
            dcc.RangeSlider(
                id="vertical-range-slider",
                min=0,
                max=9,
                marks={i: f"Label {i}" if i == 1 else str(i) for i in range(1, 6)},
                value=[4, 6],
                vertical=True,
            ),
        ],
        style={"height": "500px"},
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_element("#vertical-range-slider")
    dash_dcc.percy_snapshot("vertical range slider")

    dash_dcc.wait_for_element(
        '#vertical-range-slider .dash-slider-thumb-1[role="slider"]'
    ).click()
    dash_dcc.wait_for_element(
        '#vertical-range-slider .dash-slider-thumb-2[role="slider"]'
    ).click()
    assert dash_dcc.get_logs() == []


def test_slsl015_range_slider_step_none(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Label("Steps = Marks Slider"),
            dcc.Slider(
                id="none-step-slider",
                min=0,
                max=6,
                marks={i: f"Label {i}" if i == 1 else str(i) for i in range(1, 6)},
                step=None,
                value=4.6,
                vertical=False,
            ),
        ],
        style={"height": "500px"},
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_element("#none-step-slider")
    dash_dcc.percy_snapshot("none step slider")

    dash_dcc.wait_for_element(
        '#none-step-slider .dash-slider-thumb[aria-valuenow="4.6"]'
    )

    assert dash_dcc.get_logs() == []


def test_slsl015_range_slider_no_min_max(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Label("No Min or Max Slider"),
            dcc.Slider(
                id="no-min-max-step-slider",
                marks={i: f"Label {i}" if i == 1 else str(i) for i in range(1, 6)},
                step=None,
                value=5,
                vertical=False,
            ),
        ],
        style={"height": "500px"},
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_element("#no-min-max-step-slider")
    dash_dcc.percy_snapshot("no-min-max step slider")

    dash_dcc.wait_for_element(
        '#no-min-max-step-slider .dash-slider-thumb[aria-valuemax="5"]'
    )

    assert dash_dcc.get_logs() == []


def test_sls016_sliders_format_tooltips(dash_dcc):
    app = Dash(__name__)
    app.layout = html.Div(
        [
            dcc.Slider(
                value=34,
                min=20,
                max=100,
                id="slider",
                tooltip={
                    "template": "Custom tooltip: {value}",
                    "always_visible": True,
                    "style": {"padding": "8px"},
                },
            ),
            dcc.RangeSlider(
                value=[48, 60],
                min=20,
                max=100,
                id="range-slider",
                tooltip={"template": "Custom tooltip: {value}", "always_visible": True},
            ),
            dcc.Slider(
                min=20,
                max=100,
                id="slider-transform",
                tooltip={"always_visible": True, "transform": "transformTooltip"},
            ),
        ],
        style={"padding": "12px", "marginTop": "48px"},
    )

    dash_dcc.start_server(app)
    # dash_dcc.wait_for_element("#slider")

    dash_dcc.wait_for_text_to_equal("#slider-tooltip-1-content", "Custom tooltip: 34")
    dash_dcc.wait_for_text_to_equal(
        "#range-slider-tooltip-1-content", "Custom tooltip: 48"
    )
    dash_dcc.wait_for_text_to_equal(
        "#range-slider-tooltip-2-content",
        "Custom tooltip: 60",
    )
    dash_dcc.wait_for_style_to_equal("#slider-tooltip-1-content", "padding", "8px")

    dash_dcc.percy_snapshot("sliders-format-tooltips")

    assert dash_dcc.get_logs() == []


def test_slsl017_marks_limit_500(dash_dcc):
    """Test that slider works with exactly 500 marks"""
    app = Dash(__name__)
    marks_500 = {str(i): f"Mark {i}" for i in range(500)}
    app.layout = html.Div(
        [
            dcc.Slider(id="slider", min=0, max=499, marks=marks_500, value=250),
            html.Div(id="output"),
        ]
    )

    @app.callback(Output("output", "children"), [Input("slider", "value")])
    def update_output(value):
        return f"Selected: {value}"

    dash_dcc.start_server(app)
    dash_dcc.wait_for_text_to_equal("#output", "Selected: 250")

    # No warnings should be logged for 500 marks
    assert dash_dcc.get_logs() == []


def test_slsl018_marks_limit_exceeded(dash_dcc):
    """Test behavior when marks exceed 500 limit"""
    app = Dash(__name__)
    marks_501 = {str(i): f"Mark {i}" for i in range(501)}
    app.layout = html.Div(
        [
            dcc.Slider(id="slider", min=0, max=500, marks=marks_501, value=250),
            html.Div(id="output"),
        ]
    )

    @app.callback(Output("output", "children"), [Input("slider", "value")])
    def update_output(value):
        return f"Selected: {value}"

    dash_dcc.start_server(app)
    dash_dcc.wait_for_text_to_equal("#output", "Selected: 250")

    # Check that warning is logged
    logs = dash_dcc.get_logs()
    assert len(logs) > 0
    warning_found = any("Too many marks" in log["message"] for log in logs)
    assert warning_found, "Expected warning about too many marks not found in logs"


def test_slsl019_allow_direct_input_false(dash_dcc):
    """Test that allow_direct_input=False hides input elements for both Slider and RangeSlider"""
    app = Dash(__name__)
    app.layout = html.Div(
        [
            html.Div(
                [
                    html.Label("Slider with allow_direct_input=False"),
                    dcc.Slider(
                        id="slider-no-input",
                        min=0,
                        max=100,
                        step=5,
                        value=50,
                        allow_direct_input=False,
                    ),
                    html.Div(id="slider-output"),
                ]
            ),
            html.Div(
                [
                    html.Label("RangeSlider with allow_direct_input=False"),
                    dcc.RangeSlider(
                        id="rangeslider-no-input",
                        min=0,
                        max=100,
                        step=5,
                        value=[25, 75],
                        allow_direct_input=False,
                    ),
                    html.Div(id="rangeslider-output"),
                ]
            ),
        ]
    )

    @app.callback(
        Output("slider-output", "children"), [Input("slider-no-input", "value")]
    )
    def update_slider(value):
        return f"Slider: {value}"

    @app.callback(
        Output("rangeslider-output", "children"),
        [Input("rangeslider-no-input", "value")],
    )
    def update_rangeslider(value):
        return f"RangeSlider: {value[0]}-{value[1]}"

    dash_dcc.start_server(app)
    dash_dcc.wait_for_text_to_equal("#slider-output", "Slider: 50")
    dash_dcc.wait_for_text_to_equal("#rangeslider-output", "RangeSlider: 25-75")

    # Verify no input elements exist for slider with allow_direct_input=False
    slider_inputs = dash_dcc.find_elements("#slider-no-input .dash-range-slider-input")
    assert (
        len(slider_inputs) == 0
    ), "Expected 0 inputs for slider with allow_direct_input=False"

    # Verify no input elements exist for rangeslider with allow_direct_input=False
    rangeslider_inputs = dash_dcc.find_elements(
        "#rangeslider-no-input .dash-range-slider-input"
    )
    assert (
        len(rangeslider_inputs) == 0
    ), "Expected 0 inputs for rangeslider with allow_direct_input=False"

    # Verify sliders are still functional by clicking them
    slider = dash_dcc.find_element("#slider-no-input")
    dash_dcc.click_at_coord_fractions(slider, 0.75, 0.5)
    dash_dcc.wait_for_text_to_equal("#slider-output", "Slider: 75")

    rangeslider = dash_dcc.find_element("#rangeslider-no-input")
    # Click closer to the left to move the lower handle
    dash_dcc.click_at_coord_fractions(rangeslider, 0.1, 0.5)
    dash_dcc.wait_for_text_to_equal("#rangeslider-output", "RangeSlider: 10-75")

    assert dash_dcc.get_logs() == []


def test_slsl020_empty_mark_labels_keep_tick_alignment(dash_dcc):
    app = Dash(__name__)
    marks = {val: (str(val) if val % 10 == 0 else "") for val in range(0, 151, 5)}

    app.layout = dcc.Slider(
        id="slider-empty-mark-labels",
        min=0,
        max=150,
        step=None,
        value=0,
        marks=marks,
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_element("#slider-empty-mark-labels")

    rendered_marks = dash_dcc.find_elements(
        "#slider-empty-mark-labels .dash-slider-mark"
    )
    labeled_mark = next(mark for mark in rendered_marks if mark.text)
    empty_mark = next(mark for mark in rendered_marks if not mark.text)

    assert labeled_mark.size["height"] == 12
    assert empty_mark.size["height"] == labeled_mark.size["height"]
    assert dash_dcc.get_logs() == []


def test_slsl021_tooltip_above_next_slider(dash_dcc):
    def tooltip(always_visible):
        return {"placement": "bottom", "always_visible": always_visible}

    app = Dash(__name__)
    app.layout = html.Div(
        [
            dcc.Slider(0, 100, 1, value=10, id="first", tooltip=tooltip(True)),
            # same value as the slider above, so its thumb is under that tooltip
            dcc.Slider(0, 100, 1, value=10, id="under-first"),
            dcc.RangeSlider(
                0, 100, 1, value=[50, 70], id="range", tooltip=tooltip(True)
            ),
            dcc.Slider(0, 100, 1, value=30, id="hover", tooltip=tooltip(False)),
            dcc.Slider(0, 100, 1, value=30, id="under-hover"),
            # in a form, Radix adds a hidden input next to each thumb
            html.Form(
                dcc.Slider(0, 100, 1, value=80, id="in-form", tooltip=tooltip(False))
            ),
        ]
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_text_to_equal("#first-tooltip-1-content", "10")

    # Tooltips ignore the pointer, which also hides them from elementFromPoint
    dash_dcc.driver.execute_script(
        """
        const style = document.createElement('style');
        style.textContent = '.dash-slider-tooltip { pointer-events: auto; }';
        document.head.appendChild(style);
        """
    )

    def covered_points(content_id):
        # Sample a grid of points inside the tooltip and count the ones where
        # another element is painted on top of it.
        return dash_dcc.driver.execute_script(
            """
            const tip = document.getElementById(arguments[0]).parentElement;
            const rect = tip.getBoundingClientRect();
            let covered = 0;
            for (let fx = 0.1; fx < 1; fx += 0.2) {
                for (let fy = 0.1; fy < 1; fy += 0.2) {
                    const el = document.elementFromPoint(
                        rect.left + rect.width * fx,
                        rect.top + rect.height * fy
                    );
                    if (!tip.contains(el)) {
                        covered += 1;
                    }
                }
            }
            return covered;
            """,
            content_id,
        )

    assert covered_points("first-tooltip-1-content") == 0
    assert covered_points("range-tooltip-1-content") == 0
    assert covered_points("range-tooltip-2-content") == 0

    hover_tooltip = dash_dcc.find_element("#hover .dash-slider-tooltip")
    assert not hover_tooltip.is_displayed()

    thumb = dash_dcc.find_element("#hover .dash-slider-thumb")
    ActionChains(dash_dcc.driver).move_to_element(thumb).perform()
    until(hover_tooltip.is_displayed, 3)
    assert covered_points("hover-tooltip-1-content") == 0

    thumb.send_keys(Keys.ARROW_RIGHT)
    ActionChains(dash_dcc.driver).move_to_element(
        dash_dcc.find_element("#first")
    ).perform()
    dash_dcc.wait_for_text_to_equal("#hover-tooltip-1-content", "31")
    assert hover_tooltip.is_displayed()
    assert covered_points("hover-tooltip-1-content") == 0

    form_tooltip = dash_dcc.find_element("#in-form .dash-slider-tooltip")
    assert not form_tooltip.is_displayed()
    ActionChains(dash_dcc.driver).move_to_element(
        dash_dcc.find_element("#in-form .dash-slider-thumb")
    ).perform()
    until(form_tooltip.is_displayed, 3)

    assert dash_dcc.get_logs() == []


def test_slsl022_tooltip_follows_thumb(dash_dcc):
    tooltip = {"always_visible": True}
    app = Dash(__name__)
    app.layout = html.Div(
        [
            dcc.Slider(0, 100, 1, value=10, id="plain", tooltip=tooltip),
            dcc.Slider(
                0, 100, 1, value=10, id="reverse", reverse=True, tooltip=tooltip
            ),
            dcc.RangeSlider(0, 100, 1, value=[0, 100], id="range", tooltip=tooltip),
            html.Div(
                [
                    dcc.Slider(
                        0,
                        100,
                        1,
                        value=20,
                        id="vertical",
                        vertical=True,
                        tooltip=tooltip,
                    ),
                    dcc.Slider(
                        0,
                        100,
                        1,
                        value=20,
                        id="vertical-reverse",
                        vertical=True,
                        reverse=True,
                        tooltip=tooltip,
                    ),
                ],
                style={"display": "flex", "height": "300px"},
            ),
            html.Div(
                [
                    dcc.RangeSlider(
                        0, 100, 1, value=[0, 100], id="big", tooltip=tooltip
                    ),
                    dcc.Slider(
                        0,
                        100,
                        1,
                        value=10,
                        id="big-reverse",
                        reverse=True,
                        tooltip=tooltip,
                    ),
                ],
                style={"--Dash-Slider-Thumb-Size": "24px"},
            ),
        ],
        style={"padding": "60px"},
    )

    dash_dcc.start_server(app)
    dash_dcc.wait_for_text_to_equal("#big-reverse-tooltip-1-content", "10")
    assert dash_dcc.find_element("#big .dash-slider-thumb").size["width"] == 28

    def rects(selector):
        return dash_dcc.driver.execute_script(
            """
            return [...document.querySelectorAll(arguments[0])].map(el => {
                const {x, y, width, height} = el.getBoundingClientRect();
                return [x, y, width, height];
            });
            """,
            selector,
        )

    # Radix sets the thumb offset one render late, once it has measured the thumb
    until(
        lambda: rects(".dash-slider-thumb") == rects(".dash-slider-tooltip-anchor"), 3
    )
    assert len(rects(".dash-slider-thumb")) == 9

    assert dash_dcc.get_logs() == []
