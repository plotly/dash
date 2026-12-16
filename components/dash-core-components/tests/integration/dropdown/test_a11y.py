import pytest
from flaky import flaky
from dash import Dash, Input, Output
from dash.dcc import Dropdown
from dash.html import Div, Label, P, Span
from dash.testing.wait import until
from dropdown_utils import wait_for_focused_option, wait_for_search_focus
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from time import sleep


def test_a11y001_label_focuses_dropdown(dash_duo):
    app = Dash(__name__)
    app.layout = Label(
        [
            P("Click me", id="label"),
            Dropdown(
                id="dropdown",
                options=[1, 2, 3],
                multi=True,
                placeholder="Testing label that wraps a dropdown can trigger the dropdown",
            ),
        ],
    )

    dash_duo.start_server(app)

    dash_duo.wait_for_element("#dropdown")

    with pytest.raises(TimeoutException):
        dash_duo.wait_for_element(".dash-dropdown-options", timeout=0.25)

    dash_duo.find_element("#label").click()
    dash_duo.wait_for_element(".dash-dropdown-options")

    assert dash_duo.get_logs() == []


def test_a11y002_label_with_htmlFor_can_focus_dropdown(dash_duo):
    app = Dash(__name__)
    app.layout = Div(
        [
            Label("Click me", htmlFor="dropdown", id="label"),
            Dropdown(
                id="dropdown",
                options=[1, 2, 3],
                multi=True,
                placeholder="Testing label with `htmlFor` triggers the dropdown",
            ),
        ],
    )

    dash_duo.start_server(app)

    dash_duo.wait_for_element("#dropdown")

    with pytest.raises(TimeoutException):
        dash_duo.wait_for_element(".dash-dropdown-options", timeout=0.25)

    dash_duo.find_element("#label").click()
    dash_duo.wait_for_element(".dash-dropdown-options")

    assert dash_duo.get_logs() == []


def test_a11y003_keyboard_navigation(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=[i for i in range(0, 100)],
                multi=True,
                placeholder="Testing keyboard navigation",
            ),
        ],
    )

    dash_duo.start_server(app)

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.send_keys(Keys.ENTER)  # Open with Enter key
    dash_duo.wait_for_element(".dash-dropdown-options")

    send_keys(
        Keys.ESCAPE
    )  # Expecting focus to remain on the dropdown after escaping out
    with pytest.raises(TimeoutException):
        dash_duo.wait_for_element(".dash-dropdown-options", timeout=0.25)

    send_keys(Keys.ARROW_DOWN)  # Expecting the dropdown to open up
    dash_duo.wait_for_element(".dash-dropdown-search")

    send_keys(1)  # Expecting to be typing into the search bar
    sleep(0.2)  # Wait for search filtering to complete

    send_keys(Keys.ARROW_DOWN)  # Expecting to be navigating through the options
    sleep(0.1)  # Wait for virtualized scroll + focus
    send_keys(Keys.SPACE)  # Expecting to be selecting
    value_items = dash_duo.find_elements(".dash-dropdown-value-item")
    assert len(value_items) == 1
    assert value_items[0].text == "1"

    send_keys(Keys.ARROW_DOWN)  # Expecting to be navigating through the options
    sleep(0.1)
    send_keys(Keys.SPACE)  # Expecting to be selecting
    value_items = dash_duo.find_elements(".dash-dropdown-value-item")
    assert len(value_items) == 2
    assert [item.text for item in value_items] == ["1", "10"]

    send_keys(Keys.SPACE)  # Expecting to be de-selecting
    value_items = dash_duo.find_elements(".dash-dropdown-value-item")
    assert len(value_items) == 1
    assert value_items[0].text == "1"

    send_keys(Keys.ARROW_UP)
    send_keys(Keys.ARROW_UP)
    send_keys(Keys.ARROW_UP)  # Expecting to wrap over to the last item
    sleep(0.1)  # Wait for virtualized scroll + focus
    send_keys(Keys.SPACE)
    value_items = dash_duo.find_elements(".dash-dropdown-value-item")
    assert len(value_items) == 2
    assert [item.text for item in value_items] == ["1", "91"]

    send_keys(
        Keys.ESCAPE
    )  # Expecting focus to remain on the dropdown after escaping out
    sleep(0.25)
    value_items = dash_duo.find_elements(".dash-dropdown-value-item")
    assert len(value_items) == 2
    assert [item.text for item in value_items] == ["1", "91"]

    assert dash_duo.get_logs() == []


def test_a11y003b_keyboard_navigation_not_searchable(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=[i for i in range(0, 100)],
                multi=True,
                searchable=False,
                placeholder="Testing keyboard navigation without search",
            ),
        ],
    )

    dash_duo.start_server(app)

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.send_keys(Keys.ENTER)  # Open with Enter key
    dash_duo.wait_for_element(".dash-dropdown-options")

    send_keys(Keys.ESCAPE)
    with pytest.raises(TimeoutException):
        dash_duo.wait_for_element(".dash-dropdown-options", timeout=0.25)

    send_keys(Keys.ARROW_DOWN)  # Expecting the dropdown to open up
    dash_duo.wait_for_element(".dash-dropdown-options")
    sleep(0.1)

    send_keys(Keys.SPACE)  # Expecting to be selecting the focused first option
    value_items = dash_duo.find_elements(".dash-dropdown-value-item")
    assert len(value_items) == 1
    assert value_items[0].text == "0"

    send_keys(Keys.ARROW_DOWN)
    sleep(0.1)
    send_keys(Keys.SPACE)
    value_items = dash_duo.find_elements(".dash-dropdown-value-item")
    assert len(value_items) == 2
    assert [item.text for item in value_items] == ["0", "1"]

    send_keys(Keys.SPACE)  # Expecting to be de-selecting
    value_items = dash_duo.find_elements(".dash-dropdown-value-item")
    assert len(value_items) == 1
    assert value_items[0].text == "0"

    send_keys(Keys.ESCAPE)
    sleep(0.25)
    value_items = dash_duo.find_elements(".dash-dropdown-value-item")
    assert len(value_items) == 1
    assert value_items[0].text == "0"

    assert dash_duo.get_logs() == []


def test_a11y004_selection_visibility_single(dash_duo):
    app = Dash(__name__)
    app.layout = (
        Dropdown(
            id="dropdown",
            options=[f"Option {i}" for i in range(0, 100)],
            value="Option 71",
            multi=False,
            placeholder="Testing selected item is visible on open",
        ),
    )

    dash_duo.start_server(app)

    dash_duo.wait_for_element("#dropdown")

    dash_duo.find_element("#dropdown").click()
    dash_duo.wait_for_element(".dash-dropdown-options")

    # Wait for virtualized scroll to bring the selected option into view
    dash_duo.wait_for_element(".dash-dropdown-option.selected")
    selected_option = dash_duo.find_element(".dash-dropdown-option.selected")
    assert selected_option.text == "Option 71"
    assert selected_option.is_displayed()

    assert elements_are_visible(
        dash_duo, selected_option
    ), "Selected option should be visible when the dropdown opens"

    assert dash_duo.get_logs() == []


def test_a11y005_selection_visibility_multi(dash_duo):
    app = Dash(__name__)
    app.layout = (
        Dropdown(
            id="dropdown",
            options=[f"Option {i}" for i in range(0, 100)],
            value=[
                "Option 71",
                "Option 23",
                "Option 42",
            ],
            multi=True,
            placeholder="Testing selected item is visible on open",
        ),
    )

    dash_duo.start_server(app)

    dash_duo.wait_for_element("#dropdown")

    dash_duo.find_element("#dropdown").click()
    dash_duo.wait_for_element(".dash-dropdown-options")

    # Assert that the selected option is visible in the dropdown
    selected_options = dash_duo.find_elements(".dash-dropdown-option.selected")
    assert elements_are_visible(
        dash_duo, selected_options
    ), "Selected options should be visible when the dropdown opens"

    assert dash_duo.get_logs() == []


# ActionChains keyboard nav depends on the menu input having focus, which can
# lag menu-open under CI load and drop a keystroke; retry the test when it does.
@flaky(max_runs=3)
def test_a11y006_multi_select_keyboard_focus_retention(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=[f"Option {i}" for i in range(0, 10)],
                value=[],
                multi=True,
                searchable=True,
            ),
            Div(id="output"),
        ]
    )

    @app.callback(
        Output("output", "children"),
        Input("dropdown", "value"),
    )
    def update_output(value):
        return f"Selected: {value}"

    dash_duo.start_server(app)

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.click()
    wait_for_search_focus(dash_duo)

    # Select 3 items by alternating ArrowDown and Spacebar
    send_keys(Keys.ARROW_DOWN)  # Move to first option
    wait_for_focused_option(dash_duo, "Option 0")
    send_keys(Keys.SPACE)  # Select Option 0
    dash_duo.wait_for_text_to_equal("#output", "Selected: ['Option 0']")

    send_keys(Keys.ARROW_DOWN)  # Move to second option
    wait_for_focused_option(dash_duo, "Option 1")
    send_keys(Keys.SPACE)  # Select Option 1
    dash_duo.wait_for_text_to_equal("#output", "Selected: ['Option 0', 'Option 1']")

    send_keys(Keys.ARROW_DOWN)  # Move to third option
    wait_for_focused_option(dash_duo, "Option 2")
    send_keys(Keys.SPACE)  # Select Option 2
    dash_duo.wait_for_text_to_equal(
        "#output", "Selected: ['Option 0', 'Option 1', 'Option 2']"
    )

    assert dash_duo.get_logs() == []


def test_a11y007_opens_and_closes_without_races(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=[f"Option {i}" for i in range(0, 10)],
                value="Option 5",
                multi=False,
            ),
            Div(id="output"),
        ]
    )

    def assert_focus_in_dropdown():
        until(
            lambda: dash_duo.driver.execute_script(
                """
                const activeElement = document.activeElement;
                const dropdownContent = document.querySelector('.dash-dropdown-content');
                return dropdownContent && dropdownContent.contains(activeElement);
                """
            ),
            timeout=4,
            msg="Focus must be inside the dropdown when it opens",
        )

    @app.callback(
        Output("output", "children"),
        Input("dropdown", "value"),
    )
    def update_output(value):
        return f"Selected: {value}"

    dash_duo.start_server(app)

    # Verify initial value is set
    dash_duo.wait_for_text_to_equal("#output", "Selected: Option 5")

    dropdown = dash_duo.find_element("#dropdown")

    # Test repeated open/close to confirm no race conditions or side effects
    for i in range(3):
        # Open with Enter
        dropdown.send_keys(Keys.ENTER)
        dash_duo.wait_for_element(".dash-dropdown-options")
        assert_focus_in_dropdown()

        # Verify the value is still "Option 5" (not cleared)
        dash_duo.wait_for_text_to_equal("#output", "Selected: Option 5")

        # Close with Escape
        send_keys(Keys.ESCAPE)
        dash_duo.wait_for_no_elements(".dash-dropdown-options")

        # Verify the value is still "Option 5"
        dash_duo.wait_for_text_to_equal("#output", "Selected: Option 5")

    for i in range(3):
        # Open with mouse
        dropdown.click()
        dash_duo.wait_for_element(".dash-dropdown-options")
        assert_focus_in_dropdown()

        # Verify the value is still "Option 5" (not cleared)
        dash_duo.wait_for_text_to_equal("#output", "Selected: Option 5")

        # Close with Escape
        dropdown.click()
        dash_duo.wait_for_no_elements(".dash-dropdown-options")

        # Verify the value is still "Option 5"
        dash_duo.wait_for_text_to_equal("#output", "Selected: Option 5")

    assert dash_duo.get_logs() == []


@flaky(max_runs=3)
def test_a11y008_home_end_pageup_pagedown_navigation(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=[f"Option {i}" for i in range(0, 50)],
                multi=True,
            ),
        ]
    )

    dash_duo.start_server(app)

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.send_keys(Keys.ENTER)  # Open with Enter key
    wait_for_search_focus(dash_duo)

    # Navigate from search input to options
    send_keys(Keys.ARROW_DOWN)  # Move from search to first option
    send_keys(Keys.ARROW_DOWN)  # Move to second option
    send_keys(Keys.ARROW_DOWN)  # Move to third option
    send_keys(Keys.ARROW_DOWN)  # Move to fourth option
    wait_for_focused_option(dash_duo, "Option 3")

    send_keys(Keys.HOME)  # Should go back to search input (index 0)
    # Verify we're back at search input
    assert dash_duo.driver.execute_script(
        "return document.activeElement.type === 'search';"
    )

    # Now arrow down to first option
    send_keys(Keys.ARROW_DOWN)
    wait_for_focused_option(dash_duo, "Option 0")

    # Test End key - should go to last option
    send_keys(Keys.END)
    wait_for_focused_option(dash_duo, "Option 49")

    # Test PageUp - should jump up by 10
    send_keys(Keys.PAGE_UP)
    wait_for_focused_option(dash_duo, "Option 39")

    # Test PageDown - should jump down by 10
    send_keys(Keys.PAGE_DOWN)
    wait_for_focused_option(dash_duo, "Option 49")

    # Test PageUp from middle
    send_keys(Keys.HOME)  # Back to search input (index 0)
    send_keys(Keys.PAGE_DOWN)  # Jump to index 10 (Option 9)
    send_keys(Keys.PAGE_DOWN)  # Jump to index 20 (Option 19)
    wait_for_focused_option(dash_duo, "Option 19")

    send_keys(Keys.PAGE_UP)  # Jump to index 10 (Option 9)
    wait_for_focused_option(dash_duo, "Option 9")

    assert dash_duo.get_logs() == []


def test_a11y009_enter_on_search_selects_first_option_multi(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=["Apple", "Banana", "Cherry"],
                multi=True,
                searchable=True,
            ),
            Div(id="output"),
        ]
    )

    @app.callback(Output("output", "children"), Input("dropdown", "value"))
    def update_output(value):
        return f"Selected: {value}"

    dash_duo.start_server(app)

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.click()
    wait_for_search_focus(dash_duo)

    # Type to filter, then Enter selects the first visible option
    send_keys("a")
    dash_duo.wait_for_text_to_equal(".dash-dropdown-search", "a")
    send_keys(Keys.ENTER)
    dash_duo.wait_for_text_to_equal("#output", "Selected: ['Apple']")
    assert dash_duo.driver.execute_script(
        "return document.activeElement.type === 'search';"
    ), "Focus should remain on the search input after Enter"

    # Enter again deselects it
    send_keys(Keys.ENTER)
    dash_duo.wait_for_text_to_equal("#output", "Selected: []")
    assert dash_duo.driver.execute_script(
        "return document.activeElement.type === 'search';"
    ), "Focus should remain on the search input after deselect"

    # Filtering to a different option selects that one
    send_keys(Keys.BACKSPACE)
    send_keys("b")
    dash_duo.wait_for_text_to_equal(".dash-dropdown-search", "b")
    send_keys(Keys.ENTER)
    dash_duo.wait_for_text_to_equal("#output", "Selected: ['Banana']")

    assert dash_duo.get_logs() == []


def test_a11y010_enter_on_search_selects_first_option_single(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=["Apple", "Banana", "Cherry"],
                multi=False,
                searchable=True,
            ),
            Div(id="output"),
        ]
    )

    @app.callback(Output("output", "children"), Input("dropdown", "value"))
    def update_output(value):
        return f"Selected: {value}"

    dash_duo.start_server(app)

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.click()
    wait_for_search_focus(dash_duo)

    send_keys("a")
    dash_duo.wait_for_text_to_equal(".dash-dropdown-search", "a")
    send_keys(Keys.ENTER)
    dash_duo.wait_for_text_to_equal("#output", "Selected: Apple")

    assert dash_duo.get_logs() == []


def test_a11y011_enter_on_search_no_deselect_when_not_clearable(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=["Apple", "Banana", "Cherry"],
                value="Apple",
                multi=False,
                searchable=True,
                clearable=False,
            ),
            Div(id="output"),
        ]
    )

    @app.callback(Output("output", "children"), Input("dropdown", "value"))
    def update_output(value):
        return f"Selected: {value}"

    dash_duo.start_server(app)

    dash_duo.wait_for_text_to_equal("#output", "Selected: Apple")

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.click()
    dash_duo.wait_for_element(".dash-dropdown-search")

    # Apple is the first option and already selected; Enter should not deselect it
    send_keys(Keys.ENTER)
    sleep(0.1)
    dash_duo.wait_for_text_to_equal("#output", "Selected: Apple")

    assert dash_duo.get_logs() == []


def test_a11y012_typing_on_trigger_opens_dropdown_with_search(dash_duo):
    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=["Apple", "Banana", "Cherry"],
                searchable=True,
            ),
            Div(id="output"),
        ]
    )

    @app.callback(Output("output", "children"), Input("dropdown", "search_value"))
    def update_output(search_value):
        return f"Search: {search_value}"

    dash_duo.start_server(app)

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.send_keys("b")

    dash_duo.wait_for_element(".dash-dropdown-search")
    dash_duo.wait_for_text_to_equal("#output", "Search: b")

    # Only Banana should be visible
    options = dash_duo.find_elements(".dash-dropdown-option")
    assert len(options) == 1
    assert options[0].text == "Banana"

    # Focus should be on the search input
    assert dash_duo.driver.execute_script(
        "return document.activeElement.type === 'search';"
    ), "Focus should be on the search input after typing on the trigger"

    assert dash_duo.get_logs() == []


def test_a11y012b_tab_from_search_focuses_first_option(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=["Apple", "Banana", "Cherry"],
                searchable=True,
            ),
            Div(id="output"),
        ]
    )

    @app.callback(Output("output", "children"), Input("dropdown", "value"))
    def update_output(value):
        return f"Selected: {value}"

    dash_duo.start_server(app)

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.send_keys("b")

    dash_duo.wait_for_element(".dash-dropdown-search")

    # Tab from search input should focus the first option
    send_keys(Keys.TAB)
    sleep(0.1)

    # The dropdown should still be open
    dash_duo.wait_for_element(".dash-dropdown-options")

    # Enter selects the focused option
    send_keys(Keys.ENTER)
    dash_duo.wait_for_text_to_equal("#output", "Selected: Banana")

    assert dash_duo.get_logs() == []


def test_a11y012c_shift_tab_between_dropdowns(dash_duo):
    """Shift+Tab should move between dropdowns in a single press,
    just like forward Tab does."""
    from dash.html import Button as HtmlButton

    def shift_tab():
        actions = ActionChains(dash_duo.driver)
        actions.key_down(Keys.SHIFT).send_keys(Keys.TAB).key_up(Keys.SHIFT)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dd1",
                options=["Apple", "Banana"],
            ),
            Dropdown(
                id="dd2",
                options=["Cherry", "Date"],
            ),
            HtmlButton("after", id="after"),
        ]
    )

    dash_duo.start_server(app)
    dash_duo.wait_for_element("#dd1")

    # Focus the button at the end
    dash_duo.find_element("#after").click()
    sleep(0.1)

    # Shift+Tab once should reach dd2
    shift_tab()
    sleep(0.1)
    active = dash_duo.driver.execute_script("return document.activeElement.id;")
    assert active == "dd2", f"Expected dd2 but got {active}"

    # Shift+Tab once more should reach dd1
    shift_tab()
    sleep(0.1)
    active = dash_duo.driver.execute_script("return document.activeElement.id;")
    assert active == "dd1", f"Expected dd1 but got {active}"

    assert dash_duo.get_logs() == []


def test_a11y012d_shift_tab_after_escape_or_enter(dash_duo):
    """Shift+Tab after closing a clicked dropdown with Escape or Enter should
    move focus to the previous element rather than trapping on the focus target."""
    from dash.html import Button as HtmlButton

    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    def shift_tab():
        actions = ActionChains(dash_duo.driver)
        actions.key_down(Keys.SHIFT).send_keys(Keys.TAB).key_up(Keys.SHIFT)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            HtmlButton("before", id="before"),
            Dropdown(
                id="dd",
                options=["Apple", "Banana"],
            ),
            HtmlButton("after", id="after"),
            Div(id="output"),
        ]
    )

    @app.callback(Output("output", "children"), Input("dd", "value"))
    def update_output(value):
        return f"Selected: {value}"

    dash_duo.start_server(app)
    dash_duo.wait_for_element("#dd")

    # Click dropdown, press Escape, then Shift+Tab should reach #before
    dash_duo.find_element("#dd").click()
    dash_duo.wait_for_element(".dash-dropdown-options")
    send_keys(Keys.ESCAPE)
    with pytest.raises(TimeoutException):
        dash_duo.wait_for_element(".dash-dropdown-options", timeout=0.25)
    shift_tab()
    until(
        lambda: dash_duo.driver.execute_script("return document.activeElement.id;")
        == "before",
        timeout=2,
    )

    # Click dropdown, pick an option with Enter, then Shift+Tab should reach #before
    dash_duo.find_element("#dd").click()
    dash_duo.wait_for_element(".dash-dropdown-options")
    # The search input takes focus a frame after the options appear.
    until(
        lambda: dash_duo.driver.execute_script(
            "return document.activeElement.classList.contains('dash-dropdown-search');"
        ),
        timeout=2,
    )
    send_keys(Keys.ARROW_DOWN)
    sleep(0.1)
    send_keys(Keys.ENTER)
    dash_duo.wait_for_text_to_equal("#output", "Selected: Apple")
    shift_tab()
    until(
        lambda: dash_duo.driver.execute_script("return document.activeElement.id;")
        == "before",
        timeout=2,
    )

    assert dash_duo.get_logs() == []


def test_a11y013_enter_on_search_after_reopen_selects_correctly(dash_duo):
    def send_keys(key):
        actions = ActionChains(dash_duo.driver)
        actions.send_keys(key)
        actions.perform()

    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                id="dropdown",
                options=["Cambodia", "Cameroon", "Canada"],
                multi=False,
                searchable=True,
            ),
            Div(id="output"),
        ]
    )

    @app.callback(Output("output", "children"), Input("dropdown", "value"))
    def update_output(value):
        return f"Selected: {value}"

    dash_duo.start_server(app)

    dropdown = dash_duo.find_element("#dropdown")
    dropdown.send_keys("c")
    dash_duo.wait_for_element(".dash-dropdown-search")
    sleep(0.1)

    # Enter selects Cambodia (first result)
    send_keys(Keys.ENTER)
    dash_duo.wait_for_text_to_equal("#output", "Selected: Cambodia")

    # Type "can" — should filter to only Canada
    send_keys("c")
    sleep(0.1)
    send_keys("a")
    sleep(0.1)
    send_keys("n")
    sleep(0.1)
    options = dash_duo.find_elements(".dash-dropdown-option")
    assert len(options) == 1
    assert options[0].text == "Canada"

    # Focus should still be on the search input, not the selected option
    assert dash_duo.driver.execute_script(
        "return document.activeElement.type === 'search';"
    ), "Focus should remain on the search input while typing"

    # Enter selects Canada
    send_keys(Keys.ENTER)
    dash_duo.wait_for_text_to_equal("#output", "Selected: Canada")

    assert dash_duo.get_logs() == []


def elements_are_visible(dash_duo, elements):
    # Check if the given elements are within the visible viewport of the dropdown
    elements = elements if isinstance(elements, list) else [elements]
    dropdown_content = dash_duo.find_element(".dash-dropdown-content")

    def is_visible(el):
        return dash_duo.driver.execute_script(
            """
            const option = arguments[0];
            const container = arguments[1];
            const optionRect = option.getBoundingClientRect();
            const containerRect = container.getBoundingClientRect();
            return optionRect.top >= containerRect.top &&
                optionRect.bottom <= containerRect.bottom;
            """,
            el,
            dropdown_content,
        )

    return all([is_visible(el) for el in elements])


def test_a11y009_dropdown_component_labels_render_correctly(dash_duo):
    app = Dash(__name__)
    app.layout = Div(
        [
            Dropdown(
                options=[
                    {"label": Span("red"), "value": "red"},
                    {"label": Span("yellow"), "value": "yellow"},
                    {"label": Span("blue"), "value": "blue"},
                ],
                value=["red", "yellow", "blue"],
                id="components-label-dropdown",
                multi=True,
            ),
        ]
    )

    dash_duo.start_server(app)

    dash_duo.find_element("#components-label-dropdown").click()
    dash_duo.wait_for_element(".dash-dropdown-options")

    # Click  on the "yellow" option
    yellow_option = dash_duo.find_element(
        '.dash-dropdown-option:has(input[value="yellow"])'
    )
    yellow_option.click()

    # After interaction, verify the options render correctly
    option_elements = dash_duo.find_elements(".dash-dropdown-option")
    rendered_labels = [el.text.strip() for el in option_elements]

    assert rendered_labels == ["red", "yellow", "blue"]

    assert dash_duo.get_logs() == []
