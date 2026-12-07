# -*- coding: utf-8 -*-
import shlex
import sys
import uuid
import hashlib
import importlib
import importlib.util
from collections import abc
import subprocess
import logging
import io
import json
import secrets
import string
import inspect
import re
import os

from html import escape
from functools import wraps
from typing import Optional, Union
from .types import RendererHooks

logger = logging.getLogger()


def to_json(value):
    # pylint: disable=import-outside-toplevel
    from plotly.io.json import to_json_plotly  # type: ignore[import-untyped]

    try:
        return to_json_plotly(value)
    except TypeError as err:
        # orjson refuses to nest more than 254 containers, and each component
        # adds two or three levels, so very deep layouts hit that limit.
        # The json engine has no such limit. Other errors still propagate.
        if "Recursion limit reached" not in str(err):
            raise
        return to_json_plotly(value, engine="json")


def interpolate_str(template, **data):
    s = template
    for k, v in data.items():
        key = "{%" + k + "%}"
        s = s.replace(key, v)
    return s


def format_tag(
    tag_name, attributes, inner="", closed=False, opened=False, sanitize=False
):
    attributes = " ".join(
        [f'{k}="{escape(v) if sanitize else v}"' for k, v in attributes.items()]
    )
    tag = f"<{tag_name} {attributes}"
    if closed:
        tag += "/>"
    elif opened:
        tag += ">"
    else:
        tag += ">" + inner + f"</{tag_name}>"
    return tag


def generate_hash():
    return str(uuid.uuid4().hex).strip("-")


# pylint: disable=no-member
def patch_collections_abc(member):
    return getattr(abc, member)


class AttributeDict(dict):
    """Dictionary subclass enabling attribute lookup/assignment of keys/values.

    For example::
        >>> m = AttributeDict({'foo': 'bar'})
        >>> m.foo
        'bar'
        >>> m.foo = 'not bar'
        >>> m['foo']
        'not bar'
    ``AttributeDict`` objects also provide ``.first()`` which acts like
    ``.get()`` but accepts multiple keys as arguments, and returns the value of
    the first hit, e.g.::
        >>> m = AttributeDict({'foo': 'bar', 'biz': 'baz'})
        >>> m.first('wrong', 'incorrect', 'foo', 'biz')
        'bar'
    """

    def __setattr__(self, key, value):
        self[key] = value

    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError:
            pass
        # to conform with __getattr__ spec
        # but get out of the except block so it doesn't look like a nested err
        raise AttributeError(key)

    def set_read_only(self, names, msg="Attribute is read-only"):
        """
        Designate named attributes as read-only with the corresponding msg

        Method is additive. Making additional calls to this method will update
        existing messages and add to the current set of _read_only names.
        """
        new_read_only = {name: msg for name in names}
        if getattr(self, "_read_only", False):
            self._read_only.update(new_read_only)
        else:
            object.__setattr__(self, "_read_only", new_read_only)

    def unset_read_only(self, keys):
        if hasattr(self, "_read_only"):
            for key in keys:
                self._read_only.pop(key, None)

    def finalize(self, msg="Object is final: No new keys may be added."):
        """Prevent any new keys being set."""
        object.__setattr__(self, "_final", msg)

    def __setitem__(self, key, val):
        if key in self.__dict__.get("_read_only", {}):
            raise AttributeError(self._read_only[key], key)

        final_msg = self.__dict__.get("_final")
        if final_msg and key not in self:
            raise AttributeError(final_msg, key)

        return super().__setitem__(key, val)

    def update(self, other=None, **kwargs):
        # Overrides dict.update() to use __setitem__ above
        # Needs default `None` and `kwargs` to satisfy type checking
        source = other if other is not None else kwargs
        for k, v in source.items():
            self[k] = v

    # pylint: disable=inconsistent-return-statements
    def first(self, *names):
        for name in names:
            value = self.get(name)
            if value:
                return value
        if not names:
            return next(iter(self), {})


def create_callback_id(output, inputs, no_output=False):
    # Dots within a string ID are escaped with \. to distinguish them
    # from the separator between component-id and property.
    # For dict IDs (JSON strings) we use \u002e instead - see _concat.
    hashed_inputs = None

    def _hash_inputs():
        return hashlib.sha256(
            ".".join(str(x) for x in inputs).encode("utf-8")
        ).hexdigest()

    def _concat(x):
        nonlocal hashed_inputs
        id_str = x.component_id_str()
        if isinstance(x.component_id, dict):
            # Dict IDs are serialized as JSON strings. Using \. to escape
            # dots produces an invalid JSON escape sequence that causes
            # JSON.parse to throw SyntaxError in the frontend (see #3480).
            # \u002e is the valid JSON Unicode escape for "." and is
            # transparently decoded back to "." by JSON.parse.
            escaped = id_str.replace(".", "\\u002e")
        else:
            escaped = id_str.replace(".", "\\.")
        _id = escaped + "." + x.component_property
        if x.allow_duplicate:
            if not hashed_inputs:
                hashed_inputs = _hash_inputs()
            # Actually adds on the property part.
            _id += f"@{hashed_inputs}"
        return _id

    if no_output:
        # No output will hash the inputs.
        # For no-input callbacks, also include the call site to make each unique
        if not inputs:
            # Get the call site of the @callback decorator
            stack = inspect.stack()
            # Walk up the stack to find the actual callback call site
            # Fallback to empty hash if no external frame found
            # (skip internal dash package frames)
            dash_package_path = os.path.dirname(__file__)
            for frame_info in stack:
                # Skip frames from within the dash package itself
                if not frame_info.filename.startswith(dash_package_path):
                    call_site = f"{frame_info.filename}:{frame_info.lineno}"
                    return hashlib.sha256(call_site.encode("utf-8")).hexdigest()

        return _hash_inputs()

    if isinstance(output, (list, tuple)):
        return ".." + "...".join(_concat(x) for x in output) + ".."

    return _concat(output)


# inverse of create_callback_id - should only be relevant if an old renderer is
# hooked up to a new back end, which will only happen in special cases like
# embedded
def split_callback_id(callback_id):
    if callback_id.startswith(".."):
        return [split_callback_id(oi) for oi in callback_id[2:-2].split("...")]

    id_, prop = callback_id.rsplit(".", 1)
    return {"id": id_, "property": prop}


def stringify_id(id_) -> str:
    def _json(k, v):
        vstr = v.to_json() if hasattr(v, "to_json") else json.dumps(v)
        return f"{json.dumps(k)}:{vstr}"

    if isinstance(id_, dict):
        return "{" + ",".join(_json(k, id_[k]) for k in sorted(id_)) + "}"
    return id_


def inputs_to_dict(inputs_list):
    inputs = AttributeDict()
    for i in inputs_list:
        inputsi = i if isinstance(i, list) else [i]
        for ii in inputsi:
            id_str = stringify_id(ii["id"])
            inputs[f'{id_str}.{ii["property"]}'] = ii.get("value")
    return inputs


def convert_to_AttributeDict(nested_list):
    new_dict = []
    for i in nested_list:
        if isinstance(i, dict):
            new_dict.append(AttributeDict(i))
        else:
            new_dict.append([AttributeDict(ii) for ii in i])
    return new_dict


def inputs_to_vals(inputs):
    return [
        [ii.get("value") for ii in i] if isinstance(i, list) else i.get("value")
        for i in inputs
    ]


def run_command_with_process(cmd):
    is_win = sys.platform == "win32"
    with subprocess.Popen(shlex.split(cmd, posix=is_win), shell=is_win) as proc:
        proc.wait()
        if proc.poll() is None:
            logger.warning("🚨 trying to terminate subprocess in safe way")
            try:
                proc.communicate()
            except Exception:  # pylint: disable=broad-except
                logger.exception("🚨 first try communicate failed")
                proc.kill()
                proc.communicate()


def compute_hash(path):
    with io.open(path, encoding="utf-8") as fp:
        return hashlib.sha256(fp.read().encode("utf-8")).hexdigest()


def job(msg=""):
    def wrapper(func):
        @wraps(func)
        def _wrapper(*args, **kwargs):
            logger.info("🏗️  [%s] 🏗️️  - %s", func.__name__, msg)
            res = func(*args, **kwargs)
            logger.info("::: 🍻🍻🍻 [%s] job done 🍻🍻🍻 :::", func.__name__)
            return res

        return _wrapper

    return wrapper


def gen_salt(chars):
    return "".join(
        secrets.choice(string.ascii_letters + string.digits) for _ in range(chars)
    )


class OrderedSet(abc.MutableSet):
    def __init__(self, *args):
        self._data = []
        for i in args:
            self.add(i)

    def add(self, value):
        if value not in self._data:
            self._data.append(value)

    def discard(self, value):
        self._data.remove(value)

    def __contains__(self, x):
        return x in self._data

    def __len__(self):
        return len(self._data)

    def __iter__(self):
        yield from self._data


def coerce_to_list(obj):
    if not isinstance(obj, (list, tuple)):
        return [obj]
    return obj


def clean_property_name(name: str):
    return name.split("@")[0]


def hooks_to_js_object(hooks: Union[RendererHooks, None]) -> str:
    if hooks is None:
        return ""
    hook_str = ",".join(f"{key}: {val}" for key, val in hooks.items())

    return f"{{{hook_str}}}"


def parse_version(version):
    return tuple(int(s) for s in version.split("."))


def get_caller_name():
    stack = inspect.stack()
    for s in stack:
        if s.function == "<module>":
            return s.frame.f_locals.get("__name__", "__main__")

    return "__main__"


def pascal_case(name: Union[str, None]):
    s = re.sub(r"\s", "_", str(name))
    # Replace leading `_`
    s = re.sub("^[_]+", "", s)
    if not s:
        return s
    return s[0].upper() + re.sub(
        r"[\-_\.]+([a-z])", lambda match: match.group(1).upper(), s[1:]
    )


def get_root_path(import_name: str) -> str:
    """Find the root path of a package, or the path that contains a
    module. If it cannot be found, returns the current working
    directory.

    Not to be confused with the value returned by :func:`find_package`.

    :meta private:
    """
    # Module already imported and has a file attribute. Use that first.
    mod = sys.modules.get(import_name)

    if mod is not None and hasattr(mod, "__file__") and mod.__file__ is not None:
        return os.path.dirname(os.path.abspath(mod.__file__))

    # Next attempt: check the loader.
    try:
        spec = importlib.util.find_spec(import_name)

        if spec is None:
            raise ValueError
    except (ImportError, ValueError):
        loader = None
    else:
        loader = spec.loader

    # Loader does not exist or we're referring to an unloaded main
    # module or a main module without path (interactive sessions), go
    # with the current working directory.
    if loader is None:
        return os.getcwd()

    if hasattr(loader, "get_filename"):
        filepath = loader.get_filename(import_name)  # pyright: ignore
    else:
        # Fall back to imports.
        __import__(import_name)
        mod = sys.modules[import_name]
        filepath = getattr(mod, "__file__", None)

        # If we don't have a file path it might be because it is a
        # namespace package. In this case pick the root path from the
        # first module that is contained in the package.
        if filepath is None:
            raise RuntimeError(
                "No root path can be found for the provided module"
                f" {import_name!r}. This can happen because the module"
                " came from an import hook that does not provide file"
                " name information or because it's a namespace package."
                " In this case the root path needs to be explicitly"
                " provided."
            )

    # filepath is import_name.py for a module, or __init__.py for a package.
    return os.path.dirname(os.path.abspath(filepath))  # type: ignore[no-any-return]


def canonical_import_name(module_file: str) -> Optional[str]:
    """Best-effort dotted import name for a running main module.

    Mirrors how the FastAPI backend derives the uvicorn import string
    (see ``dash/backends/_fastapi.py``): the path relative to the current
    working directory with the separator replaced by dots, so a nested
    ``package/app.py`` is aliased under ``package.app`` rather than just
    ``app``. Falls back to the bare basename when the file lives outside the
    cwd (e.g. ``python some/dir/app.py`` where only the script's own directory
    is on ``sys.path``).

    :meta private:
    """
    try:
        rel_path = os.path.relpath(os.path.abspath(module_file), os.getcwd())
    except (ValueError, OSError):
        rel_path = os.path.basename(module_file)
    if rel_path == os.pardir or rel_path.startswith(os.pardir + os.sep):
        rel_path = os.path.basename(module_file)
    parts = os.path.splitext(rel_path)[0].split(os.sep)
    if not all(part.isidentifier() for part in parts):
        return None
    return ".".join(parts)


def alias_main_module(caller_name: str) -> None:
    """Pre-register the running main module under its canonical import name.

    When the app module runs as a script (``__main__``), or is re-executed by
    multiprocessing's spawn as ``__mp_main__`` (e.g. in the worker process of
    uvicorn's reloader), a later import of the same file by its real name
    ("app:server" import strings) would execute the module a second time,
    registering every callback twice. Pre-registering the running module under
    its canonical import name makes that import resolve to this module instead
    of re-executing the file. See issue #3818.

    :meta private:
    """
    if caller_name not in ("__main__", "__mp_main__"):
        return
    module = sys.modules.get(caller_name)
    if module is None:
        return
    module_file = getattr(module, "__file__", None)
    if not module_file:
        return
    import_name = canonical_import_name(module_file)
    if import_name is None or import_name in sys.modules:
        return
    try:
        # find_spec imports the parent package of a dotted name. Skip the alias
        # when that parent is not a package: the import can only fail, and for
        # ``python app/app.py`` the parent ``app`` is the running script itself,
        # which would execute a second time. See issue #4011.
        top_level = import_name.partition(".")[0]
        if top_level != import_name and top_level not in sys.modules:
            top_spec = importlib.util.find_spec(top_level)
            if top_spec is None or top_spec.submodule_search_locations is None:
                return
        spec = importlib.util.find_spec(import_name)
        if (
            spec is not None
            and spec.origin is not None
            and os.path.samefile(spec.origin, module_file)
        ):
            sys.modules[import_name] = module
    except (ImportError, ValueError, OSError):
        # Aliasing is a best-effort optimization to avoid re-executing the
        # module: find_spec may raise ImportError/ValueError if the name isn't
        # importable (e.g. a namespace package or a parent __init__ that errors)
        # and samefile may raise OSError if spec.origin no longer exists. In any
        # of these cases we simply skip the alias and let the normal import run.
        pass
