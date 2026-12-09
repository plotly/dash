import pytest

from dash._utils import OrderedSet


def test_ordered_set_discard_missing_is_noop():
    ordered = OrderedSet()
    ordered.add(1)
    ordered.add(2)

    # MutableSet.discard must not raise for a missing element.
    ordered.discard(99)

    assert list(ordered) == [1, 2]


def test_ordered_set_discard_present():
    ordered = OrderedSet()
    ordered.add(1)
    ordered.add(2)

    ordered.discard(1)

    assert list(ordered) == [2]


def test_ordered_set_remove_missing_raises_key_error():
    ordered = OrderedSet()
    ordered.add(1)

    with pytest.raises(KeyError):
        ordered.remove(99)


def test_ordered_set_intersection_update():
    ordered = OrderedSet()
    ordered.add(1)
    ordered.add(2)

    ordered &= {2}

    assert list(ordered) == [2]


def test_ordered_set_difference_update_with_missing():
    ordered = OrderedSet()
    ordered.add(1)
    ordered.add(2)

    ordered -= {2, 99}

    assert list(ordered) == [1]


def test_ordered_set_init_from_iterable_deduplicates_in_order():
    assert list(OrderedSet([2, 1, 2, 3, 1])) == [2, 1, 3]


def test_ordered_set_difference_and_intersection():
    ordered = OrderedSet([1, 2, 3])

    assert list(ordered - {2}) == [1, 3]
    assert list(ordered & {2, 3}) == [2, 3]
    assert list(ordered | {3, 4}) == [1, 2, 3, 4]
