import json

import pytest

import dash._utils as utils
from dash import html


def test_ddut001_attribute_dict():
    a = utils.AttributeDict()

    assert str(a) == "{}"
    with pytest.raises(AttributeError):
        a.k
    with pytest.raises(KeyError):
        a["k"]
    assert a.first("no", "k", "nope") is None

    a.k = 1

    assert a.k == 1
    assert a["k"] == 1
    assert a.first("no", "k", "nope") == 1

    a["k"] = 2

    assert a.k == 2
    assert a["k"] == 2

    a.set_read_only(["k"], "boo")

    with pytest.raises(AttributeError) as err:
        a.k = 3
    assert err.value.args == ("boo", "k")
    assert a.k == 2
    assert a._read_only == {"k": "boo"}

    with pytest.raises(AttributeError) as err:
        a["k"] = 3
    assert err.value.args == ("boo", "k")
    assert a.k == 2

    a.set_read_only(["q"])

    with pytest.raises(AttributeError) as err:
        a.q = 3
    assert err.value.args == ("Attribute is read-only", "q")
    assert "q" not in a
    assert a._read_only == {"k": "boo", "q": "Attribute is read-only"}

    a.finalize("nope")

    with pytest.raises(AttributeError) as err:
        a.x = 4
    assert err.value.args == ("nope", "x")
    assert "x" not in a

    a.finalize()

    with pytest.raises(AttributeError) as err:
        a.x = 4
    assert err.value.args == ("Object is final: No new keys may be added.", "x")
    assert "x" not in a


@pytest.mark.parametrize(
    "value,expected",
    [
        ("foo_bar", "FooBar"),
        ("", ""),
        ("fooBarFoo", "FooBarFoo"),
        ("foo bar", "FooBar"),
        ("foo-bar", "FooBar"),
        ("__private_prop", "PrivateProp"),
        ("double__middle___triple", "DoubleMiddleTriple"),
    ],
)
def test_ddut002_pascal_case(value, expected):
    assert utils.pascal_case(value) == expected


def _nested_divs(depth, as_list):
    node = html.Div("leaf", id="leaf")
    for _ in range(depth):
        node = html.Div([node] if as_list else node)
    return node


@pytest.mark.parametrize(
    "depth,as_list",
    [(126, False), (127, False), (300, False), (84, True), (85, True), (200, True)],
)
def test_ddut003_to_json_deep_component_tree(depth, as_list):
    # orjson stops at 254 nested containers, which a component tree reaches
    # at about 127 levels (85 with list children).
    data = json.loads(utils.to_json(_nested_divs(depth, as_list)))

    levels = 0
    while isinstance(data["props"]["children"], (dict, list)):
        child = data["props"]["children"]
        data = child[0] if as_list else child
        levels += 1
    assert levels == depth
    assert data["props"] == {"children": "leaf", "id": "leaf"}


def test_ddut004_to_json_unserializable_still_raises():
    with pytest.raises(TypeError):
        utils.to_json({"value": object()})
