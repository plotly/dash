from dash import Dash, Input, Output, dcc, html


def test_rdcc001_typing_mid_textarea_keeps_caret(dash_duo):
    app = Dash(__name__)
    app.layout = html.Div(
        [dcc.Textarea(id="txt", value="abcdef"), html.Div(id="out")]
    )

    @app.callback(Output("out", "children"), Input("txt", "value"))
    def echo(value):
        return value

    dash_duo.start_server(app)
    dash_duo.wait_for_text_to_equal("#out", "abcdef")

    txt = dash_duo.find_element("#txt")
    txt.click()
    dash_duo.driver.execute_script("arguments[0].setSelectionRange(3, 3)", txt)
    txt.send_keys("XY")

    dash_duo.wait_for_text_to_equal("#out", "abcXYdef")
    assert txt.get_attribute("value") == "abcXYdef"
