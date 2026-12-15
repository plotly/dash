"""JSON for callback responses, layouts and the other payloads Dash sends.

plotly's ``to_json_plotly`` hands the whole payload to orjson, and when one
value is not orjson-native (a component, a figure, a ``pd.Timestamp``) it
walks every value in Python and dumps again. Here the encoder converts only
the values it cannot take itself: orjson when installed, otherwise msgspec
(``dash[shared_storage]``) when installed. With neither, or for anything
either fails on, plotly does the work, so the output and the errors stay
plotly's.
"""
import functools

try:
    import msgspec
except ImportError:
    msgspec = None  # type: ignore[assignment]

# pylint: disable-next=import-error
from _plotly_utils.optional_imports import get_module  # type: ignore[import-untyped]
from plotly.io._json import (  # type: ignore[import-untyped]
    clean_to_json_compatible,
    config,
    to_json_plotly,
)

try:
    from plotly.io._json import _safe, _swap_orjson  # type: ignore[import-untyped]
except ImportError:  # plotly < 5.15
    _safe = None


def _modules():
    return {
        "sage_all": get_module("sage.all", should_load=False),
        "np": get_module("numpy", should_load=False),
        "pd": get_module("pandas", should_load=False),
        "image": get_module("PIL.Image", should_load=False),
    }


def _convert(value, native):
    if isinstance(value, (dict, list, tuple)):
        # the encoder only asks about these when they sit where JSON can't
        # hold them (a tuple dict key); converting would loop forever
        raise TypeError(f"Type is not JSON serializable: {type(value).__name__}")
    to_plotly_json = getattr(value, "to_plotly_json", None)
    if to_plotly_json is not None:
        return to_plotly_json()
    cleaned = clean_to_json_compatible(
        value, numpy_allowed=native, datetime_allowed=native, modules=_modules()
    )
    if cleaned is value:
        raise TypeError(f"Type is not JSON serializable: {type(value).__name__}")
    return cleaned


def _orjson_numpy_default(value):
    return _convert(value, native=True)


_ORJSON_DATETIME_UNITS = ("Y", "M", "W", "D", "h", "m", "s", "ms", "us", "ns")


def _orjson_takes(np, value):
    kind = value.dtype.kind
    if kind in "biuf":
        return True
    if kind != "M":
        return False
    # orjson writes NaT as a date in 1677 and drops nanoseconds
    unit = np.datetime_data(value.dtype)[0]
    if unit not in _ORJSON_DATETIME_UNITS or np.isnat(value).any():
        return False
    return unit != "ns" or not (value.view("i8") % 1000).any()


def _orjson_default(orjson, value):
    np = get_module("numpy", should_load=False)
    if (
        np is not None
        and isinstance(value, (np.ndarray, np.generic))
        and _orjson_takes(np, value)
    ):
        return orjson.Fragment(
            orjson.dumps(
                value,
                default=_orjson_numpy_default,
                option=orjson.OPT_SERIALIZE_NUMPY,
            )
        )
    return _convert(value, native=True)


def _is_nat(value):
    np = get_module("numpy", should_load=False)
    pd = get_module("pandas", should_load=False)
    return (pd is not None and value is pd.NaT) or (
        np is not None and isinstance(value, np.datetime64) and np.isnat(value)
    )


def _msgspec_hook(value):
    # numpy scalars subclass float and int, but msgspec takes only exact types
    if isinstance(value, float):
        return float(value)
    if isinstance(value, int):
        return int(value)
    if _is_nat(value):
        return None
    pd = get_module("pandas", should_load=False)
    if pd is not None:
        # isoformat keeps nanoseconds, which to_pydatetime drops
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
        if isinstance(value, (pd.Series, pd.Index)) and value.dtype.kind == "M":
            return value.tolist()
    return _convert(value, native=False)


if msgspec is not None:
    try:
        _msgspec_encoder = msgspec.json.Encoder(
            enc_hook=_msgspec_hook, decimal_format="number"
        )
    except TypeError:  # msgspec < 0.17
        msgspec = None  # type: ignore[assignment]
if msgspec is not None:
    _ENCODE_ERRORS: tuple = (
        TypeError,
        ValueError,
        OverflowError,
        RecursionError,
        msgspec.MsgspecError,
    )
else:
    _ENCODE_ERRORS = (TypeError, ValueError, OverflowError, RecursionError)


def to_json(value):
    if _safe is None:
        return to_json_plotly(value)
    orjson = (
        get_module("orjson", should_load=True)
        if config.default_engine != "json"
        else None
    )
    if orjson is not None and not hasattr(orjson, "Fragment"):  # orjson < 3.9
        orjson = None
    if orjson is None and msgspec is None:
        return to_json_plotly(value)
    try:
        if orjson is not None:
            out = orjson.dumps(
                value,
                default=functools.partial(_orjson_default, orjson),
                option=orjson.OPT_NON_STR_KEYS,
            )
        else:
            out = _msgspec_encoder.encode(value)
            # msgspec writes Decimal as is, so a NaN or Infinity value (and
            # before 0.23 a Decimal dict key) gives invalid JSON. Checking the
            # syntax is cheap.
            msgspec.json.decode(out, type=msgspec.Raw)
    except _ENCODE_ERRORS:
        return to_json_plotly(value)
    return _safe(out.decode("utf8"), _swap_orjson)
