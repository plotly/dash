from __future__ import annotations

from contextvars import copy_context, ContextVar
import asyncio
import concurrent.futures
import json
import logging
import queue
from typing import TYPE_CHECKING, Any, Callable, Dict, List
import sys
import mimetypes
import hashlib
import inspect
import pkgutil
import time
import os
import subprocess
import threading
from urllib.parse import urlparse

try:
    from fastapi import FastAPI, Request, Response, Body
    from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
    from fastapi.routing import APIRoute
    from fastapi.staticfiles import StaticFiles
    from starlette.responses import Response as StarletteResponse
    from starlette.datastructures import Headers, MutableHeaders
    from starlette.exceptions import HTTPException
    from starlette.requests import HTTPConnection
    from starlette.routing import Match
    from starlette.types import ASGIApp, Message, Scope, Receive, Send
    from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState
    import uvicorn
except ImportError as _err:
    raise ImportError(
        "All dependencies not installed. Please install it with `dash[fastapi]` to use the FastAPI backend."
    ) from _err

import janus

from dash.fingerprint import check_fingerprint
from dash import _validate
from dash._get_app import app_context
from dash._streaming import (
    STREAM_HEADERS,
    STREAM_MIMETYPE,
    StreamedCallbackResponse,
    _shutdown as _streaming_shutdown,
    keepalive_seconds,
    marker_ndjson_aiter,
    to_json,
)
from dash._callback import get_stream_connection_id
from dash._stream_hub import (
    STREAM_ACK,
    STREAM_CANCEL_ACK,
    async_downlink_marker,
    cancel_stream,
    install_stream_shutdown_handler,
    shutdown_active_streams,
    spawn_async_pump,
)
from dash.exceptions import PreventUpdate, InvalidResourceError
from dash._compression import decompress_payload
from .base_server import (
    BaseDashServer,
    RequestAdapter,
    ResponseAdapter,
)
from .ws import (
    DashWebsocketCallback,
    run_ws_sender,
    run_callback_in_executor,
    run_callback_on_loop,
    make_callback_done_handler,
    make_stream_frame_emitter,
    shutdown_ws_connection,
)
from ._utils import call_after_request_hook, format_traceback_html

if TYPE_CHECKING:  # pragma: no cover - typing only
    from dash import Dash

logger = logging.getLogger(__name__)


def _run_subprocess(args, env):
    proc = subprocess.Popen(args, env=env)  # pylint: disable=R1732
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except (KeyboardInterrupt, subprocess.TimeoutExpired):
            proc.kill()
            proc.wait()


class FastAPIResponseAdapter(ResponseAdapter):
    """
    A custom Response class that wraps FastAPI's JSONResponse
    and provides a set_response() method for compatibility with Dash's callback system.
    """

    @property
    def callback_response(self):
        """Get the response object to be returned from a callback."""
        print(
            "Cannot access callback_response directly on FastAPIResponseAdapter. Use set_response() to create a response with data."
        )
        raise NotImplementedError()

    def set_response(self, **kwargs):
        """
        Set the response data. This method provides compatibility with Flask's Response.set_data().
        """
        data = kwargs.get("data")
        if isinstance(data, (str, bytes, bytearray)):
            # Already-serialized JSON, like the Flask adapter's default content type.
            resp = Response(content=data, media_type="application/json")
        else:
            resp = JSONResponse(content=data)
        if self._headers:
            for key, value in self._headers.items():
                if isinstance(value, list):
                    for v in value:
                        resp.headers.append(key, v)
                else:
                    resp.headers[key] = value
        if self._cookies:
            for key, (value, cookie_kwargs) in self._cookies.items():
                resp.set_cookie(key, value, **cookie_kwargs)
        return resp


_current_request_var = ContextVar("dash_current_request", default=None)


def set_current_request(req):
    return _current_request_var.set(req)


def reset_current_request(token):
    _current_request_var.reset(token)


def get_current_request() -> Request:
    req = _current_request_var.get()
    if req is None:
        raise RuntimeError("No active request in context")
    return req


def _index_handler(dash_app: Dash):
    async def index(request: Request):
        request_token = set_current_request(request)
        app_token = app_context.set(dash_app)
        try:
            response = Response(content=dash_app.index(), media_type="text/html")
        finally:
            app_context.reset(app_token)
            reset_current_request(request_token)
        if request.method == "HEAD":
            # Keep the representation's Content-Length without sending the body.
            response.body = b""
        return response

    return index


class _DashIndexFallback:
    """Try Dash indexes after the host router has exhausted its explicit routes."""

    def __init__(self, fallback: ASGIApp):
        self.fallback = fallback
        self.routes: list[APIRoute] = []

    def add_route(self, route: APIRoute) -> None:
        self.routes.append(route)
        # Every path has the same catch-all suffix; prefer the longest app prefix.
        self.routes.sort(key=lambda item: len(item.path), reverse=True)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        for route in self.routes:
            match, child_scope = route.matches(scope)
            if match == Match.FULL:
                scope.update(child_scope)
                await route.handle(scope, receive, send)
                return
        await self.fallback(scope, receive, send)


_ENV_CONFIG = "_DASH_FASTAPI_CONFIG"


def _replay_body(body: bytes, receive: Receive) -> Receive:
    """ASGI receive that sends an already read request body once."""
    sent = False

    async def replay():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return replay


def _hook_response(result: Any) -> StarletteResponse:
    """Turn a before_request hook's return value into a response, following the
    Flask/Quart contract: a response, a body, ``(body, status)``,
    ``(body, headers)`` or ``(body, status, headers)``."""
    if isinstance(result, StarletteResponse):
        return result
    status, headers = 200, None
    if isinstance(result, tuple):
        if len(result) == 3:
            result, status, headers = result
        elif isinstance(result[1], (dict, Headers, list, tuple)):
            result, headers = result
        else:
            result, status = result
    if isinstance(status, str):
        status = int(status.split(" ", 1)[0])
    if isinstance(headers, (list, tuple)):
        headers = dict(headers)
    if isinstance(result, (dict, list)):
        return JSONResponse(content=result, status_code=status, headers=headers)
    return Response(content=result, status_code=status, headers=headers)


class DashMiddleware:  # pylint: disable=too-few-public-methods
    """Consolidated middleware for all Dash/FastAPI integration needs."""

    def __init__(
        self,
        app: ASGIApp,
        dash_app: Dash,
        dash_server: FastAPIDashServer,
        before_request_funcs: list,
        after_request_funcs: list,
        enable_timing: bool = False,
    ) -> None:
        self.app = app
        self.dash_app = dash_app
        self.dash_server = dash_server
        self.before_request_funcs = before_request_funcs
        self.after_request_funcs = after_request_funcs
        self.enable_timing = enable_timing
        self._dev_tools_initialized = False

    async def _initialize_dev_tools(self) -> None:
        """Initialize dev tools from environment config on first run."""
        if not self._dev_tools_initialized:
            config = json.loads(os.getenv(_ENV_CONFIG, "{}"))
            if config:
                self.dash_app.enable_dev_tools(**config, first_run=False)
            self._dev_tools_initialized = True

    async def _setup_timing(self, request: Request) -> bytes | None:
        """Set up timing information for the request.

        Returns the request body when it had to be read to parse the JSON.
        """
        body = None
        request.state.json_body = None
        try:
            if request.headers.get("content-type", "").startswith("application/json"):
                body = await request.body()
                request.state.json_body = json.loads(body)
        except Exception:  # pylint: disable=broad-exception-caught
            request.state.json_body = None
        if self.enable_timing:
            request.state.timing_information = {
                "__dash_server": {"dur": time.time(), "desc": None}
            }
        return body

    async def _run_before_hooks(self) -> Any:
        """Run the before-request hooks, returning the first non-None result."""
        for func in self.before_request_funcs:
            result = func()
            if inspect.isawaitable(result):
                result = await result
            if result is not None:
                return result
        return None

    async def _run_after_hooks(self, response: StarletteResponse) -> Any:
        for func in reversed(self.after_request_funcs):
            response = await call_after_request_hook(func, response)
        return response

    def _after_hooks_send(
        self, request: Request, scope: Scope, receive: Receive, send: Send
    ) -> Send:
        """Wrap ``send`` so the after_request hooks see the response before its
        headers go out, and can edit it or swap it for another one."""
        if not self.after_request_funcs:
            return send
        hooks_ran = replaced = False

        async def hooked_send(message: Message) -> None:
            nonlocal hooks_ran, replaced
            if replaced:
                return
            # Hooks run once: an error response sent after a hook raised
            # goes out as is.
            if message["type"] != "http.response.start" or hooks_ran:
                await send(message)
                return
            hooks_ran = True
            original = Response(status_code=message["status"])
            original.raw_headers = list(message.get("headers", []))
            token = set_current_request(request)
            try:
                response = await self._run_after_hooks(original)
            finally:
                reset_current_request(token)
            if response is not original:
                replaced = True
                await _hook_response(response)(scope, receive, send)
                return
            await send(
                {
                    **message,
                    "status": response.status_code,
                    "headers": response.raw_headers,
                }
            )

        return hooked_send

    def _finalize_timing(self, request: Request) -> dict | None:
        """Calculate final timing information and return headers to add."""
        if not self.enable_timing or not hasattr(request.state, "timing_information"):
            return None

        timing_information = request.state.timing_information
        dash_total = timing_information.get("__dash_server", None)
        if dash_total is not None:
            dash_total["dur"] = round((time.time() - dash_total["dur"]) * 1000)

        return timing_information

    async def _handle_error(
        self, error: Exception, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """Handle exceptions during request processing."""
        if isinstance(error, PreventUpdate):
            response = Response(status_code=204)
        elif isinstance(error, InvalidResourceError):
            self.dash_app.logger.warning("%s", error)
            response = Response(status_code=404)
        elif isinstance(error, HTTPException):
            response = JSONResponse(
                status_code=error.status_code,
                content={"detail": error.detail},
                headers=error.headers,
            )
        elif self.dash_server.error_handling_mode in ["raise", "prune"]:
            tb = self.dash_server._get_traceback(None, error)  # pylint: disable=W0212
            response = Response(content=tb, media_type="text/html", status_code=500)
        else:
            response = JSONResponse(
                status_code=500,
                content={
                    "error": "InternalServerError",
                    "message": "An internal server error occurred.",
                },
            )
        await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Handle lifespan events (startup/shutdown)

        if scope["type"] == "lifespan":
            await self._initialize_dev_tools()

            async def _receive_with_shutdown():
                msg = await receive()
                if msg.get("type") == "lifespan.startup":
                    _streaming_shutdown.clear()
                    install_stream_shutdown_handler()
                elif msg.get("type") == "lifespan.shutdown":
                    shutdown_active_streams()
                return msg

            await self.app(scope, _receive_with_shutdown, send)
            return

        if scope["type"] == "websocket":
            await self._gate_websocket(scope, receive, send)
            return

        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # before_request hooks run for every route, like Flask and Quart. Only
        # Dash's own routes get their JSON body parsed and timing recorded, so
        # user routes keep their raw body stream.
        is_dash_route = self._is_dash_route(scope)
        request = Request(scope, receive=receive)
        token = set_current_request(request)
        hooked_send = self._after_hooks_send(request, scope, receive, send)

        try:
            body = None
            if is_dash_route:
                body = await self._setup_timing(request)
            else:
                request.state.json_body = None

            denied = await self._run_before_hooks()
            if denied is not None:
                await _hook_response(denied)(scope, receive, hooked_send)
                return

            if not is_dash_route:
                # User routes keep their own error handling.
                reset_current_request(token)
                token = None
                await self.app(scope, receive, hooked_send)
                return

            if body is not None:
                # The body stream is consumed, replay it for handlers reading it.
                receive = _replay_body(body, receive)
            await self.app(scope, receive, hooked_send)

            self._finalize_timing(request)

        except Exception as e:  # pylint: disable=W0718
            await self._handle_error(e, scope, receive, hooked_send)
        finally:
            if token is not None:
                reset_current_request(token)

    def _is_dash_route(self, scope: Scope) -> bool:
        path = scope["path"]
        # When mounted under a parent app the path still carries the mount
        # prefix, which Starlette also reports as root_path.
        root_path = scope.get("root_path", "")
        if root_path and (path == root_path or path.startswith(root_path + "/")):
            path = path[len(root_path) :] or "/"
        prefix = self.dash_app.config.routes_pathname_prefix
        return (
            path.startswith(prefix.rstrip("/") + "/_dash-")
            or path in (prefix, prefix.rstrip("/"))
            or path in self.dash_app.routes
        )

    async def _gate_websocket(self, scope: Scope, receive: Receive, send: Send):
        """Run the before_request hooks on the WebSocket handshake so the
        WebSocket callback transport has the same access check as HTTP."""
        connection = HTTPConnection(scope)
        connection.state.json_body = None
        token = set_current_request(connection)
        try:
            denied = await self._run_before_hooks()
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception("before_request hook failed, rejecting WebSocket")
            denied = True
        finally:
            reset_current_request(token)
        if denied is not None:
            # Closing before accept makes the server reject the handshake (403).
            await send({"type": "websocket.close", "code": 1008})
            return
        await self.app(scope, receive, send)


class FastAPIDashServer(BaseDashServer[FastAPI]):
    websocket_capability: bool = True
    downlink_mode: str = "stream"

    def __init__(self, server: FastAPI):
        super().__init__(server)
        self.server_type = "fastapi"
        self.error_handling_mode = "ignore"
        self.request_adapter = FastAPIRequestAdapter
        self.response_adapter = FastAPIResponseAdapter
        self._before_request_funcs: List[Callable[[], Any]] = []
        self._after_request_funcs: List[Callable[[], Any]] = []
        self._enable_timing = False

    def __call__(self, *args: Any, **kwargs: Any):
        # ASGI: pass through to FastAPI
        return self.server(*args, **kwargs)

    @staticmethod
    # pylint: disable=W0613
    def create_app(name: str = "__main__", config: Dict[str, Any] | None = None):
        app = FastAPI()

        if config:
            for key, value in config.items():
                setattr(app.state, key, value)
        return app

    def register_assets_blueprint(
        self, blueprint_name: str, assets_url_path: str, assets_folder: str
    ):
        try:
            self.server.mount(
                assets_url_path,
                StaticFiles(directory=assets_folder),
                name=blueprint_name,
            )
        except RuntimeError:
            # directory doesnt exist
            pass

    def register_error_handlers(self):
        self.error_handling_mode = "ignore"

    def _get_traceback(self, _secret, error: Exception):
        return format_traceback_html(
            error, self.error_handling_mode, "FastAPI Debugger", "FastAPI"
        )

    def register_prune_error_handler(self, _secret, prune_errors):
        if prune_errors:
            self.error_handling_mode = "prune"
        else:
            self.error_handling_mode = "raise"

    def _html_response_wrapper(self, view_func: Callable[..., Any] | str):
        async def wrapped(*_args, **_kwargs):
            # If view_func is a function, call it; if it's a string, use it directly
            html = view_func() if callable(view_func) else view_func
            return Response(content=html, media_type="text/html")

        return wrapped

    def setup_index(self, dash_app: Dash):
        # pylint: disable=protected-access
        dash_app._add_url("", _index_handler(dash_app), methods=["GET"])

    def setup_catchall(self, dash_app: Dash):
        router = self.server.router
        fallback = router.default
        if not isinstance(fallback, _DashIndexFallback):
            fallback = _DashIndexFallback(fallback)
            router.default = fallback

        # Dispatch through FastAPI to preserve host dependencies and their overrides.
        fallback.add_route(
            router.route_class(
                dash_app.config.routes_pathname_prefix + "{path:path}",
                _index_handler(dash_app),
                methods=["GET", "HEAD"],
                dependencies=router.dependencies,
                dependency_overrides_provider=router.dependency_overrides_provider,
                include_in_schema=False,
            )
        )

    def add_url_rule(
        self,
        rule: str,
        view_func: Callable[..., Any] | str,
        endpoint: str | None = None,
        methods: list[str] | None = None,
        include_in_schema: bool = False,
    ):
        if rule == "":
            rule = "/"
        if isinstance(view_func, str):
            # Wrap string or sync function to async FastAPI handler
            view_func = self._html_response_wrapper(view_func)
        self.server.add_api_route(
            rule,
            view_func,
            methods=methods or ["GET"],
            name=endpoint,
            include_in_schema=include_in_schema,
        )

    def before_request(self, func: Callable[[], Any] | None):
        if func is not None:
            self._before_request_funcs.append(func)

    def after_request(self, func: Callable[[], Any] | None):
        if func is not None:
            self._after_request_funcs.append(func)

    def has_request_context(self) -> bool:
        try:
            get_current_request()
            return True
        except RuntimeError:
            return False

    def run(self, dash_app: Dash, host, port, debug, **kwargs):  # pylint: disable=R0912
        frame = inspect.stack()[2]
        if debug and kwargs.get("reload") is None:
            kwargs["reload"] = True

        # Check if we're running in a thread (e.g., from testing framework)
        # If so, run uvicorn directly instead of spawning a subprocess
        is_threaded = threading.current_thread() != threading.main_thread()

        if is_threaded:
            # Running in a thread (testing context) - use uvicorn.Server
            # This allows graceful shutdown via should_exit flag
            kwargs.pop("reload", None)  # Reload not supported in threaded mode
            config = uvicorn.Config(self.server, host=host, port=port, **kwargs)
            server = uvicorn.Server(config)
            # Store server reference on the app for graceful shutdown
            dash_app._uvicorn_server = server  # pylint: disable=protected-access
            server.run()
        else:
            # Running in main thread (normal context) - use subprocess
            file_path = frame.filename
            rel_path = os.path.relpath(file_path, os.getcwd())

            # Check if the file is outside the current working directory
            if rel_path.startswith(".."):
                # File is outside cwd, try to find the module name from sys.modules
                module_name = None
                for mod_name, mod in sys.modules.items():
                    if hasattr(mod, "__file__") and mod.__file__:
                        if os.path.abspath(mod.__file__) == os.path.abspath(file_path):
                            module_name = mod_name
                            break

                # If we still can't find it, raise an error
                if not module_name:
                    raise RuntimeError(
                        f"Cannot determine module name for {file_path}. "
                        "The file is outside the current working directory and not found in sys.modules. "
                        "Please ensure the FastAPI app is being run from a file within the current working directory."
                    )
            else:
                # File is within cwd, use relative path
                module_name = os.path.splitext(rel_path)[0].replace(os.sep, ".")

            # Find the Dash app variable name by inspecting the calling frame
            dash_var_name = None
            calling_frame = frame.frame
            for var_name, var_value in calling_frame.f_locals.items():
                if var_value is dash_app:
                    dash_var_name = var_name
                    break

            # If not found in locals, check globals
            if not dash_var_name:
                for var_name, var_value in calling_frame.f_globals.items():
                    if var_value is dash_app:
                        dash_var_name = var_name
                        break

            # Construct the app path - use .server to access the FastAPI instance
            if dash_var_name:
                app_path = f"{module_name}:{dash_var_name}.server"
            else:
                # Fallback to looking for 'server' variable (old behavior)
                app_path = f"{module_name}:server"

            uvicorn_args = [
                sys.executable,
                "-m",
                "uvicorn",
                app_path,
                "--host",
                str(host),
                "--port",
                str(port),
            ]
            if kwargs.get("reload"):
                uvicorn_args.append("--reload")
                for directory in kwargs.get("reload_dirs") or []:
                    uvicorn_args.extend(["--reload-dir", str(directory)])
                for pattern in kwargs.get("reload_excludes") or []:
                    uvicorn_args.extend(["--reload-exclude", str(pattern)])
                for pattern in kwargs.get("reload_includes") or []:
                    uvicorn_args.extend(["--reload-include", str(pattern)])

            dev_tools = dash_app._dev_tools  # pylint: disable=W0212
            config = dict(
                {"debug": debug} if debug else {"debug": False},
                **{f"dev_tools_{k}": v for k, v in dev_tools.items()},
            )
            env = os.environ.copy()
            env[_ENV_CONFIG] = json.dumps(config)

            # Add any other kwargs as CLI args if needed

            _run_subprocess(uvicorn_args, env)

    def make_response(
        self,
        data: str | bytes | bytearray,
        mimetype: str | None = None,
        content_type: str | None = None,
        status: int | None = None,
    ):
        headers = {}
        if mimetype:
            headers["content-type"] = mimetype
        if content_type:
            headers["content-type"] = content_type
        return Response(content=data, headers=headers, status_code=status or 200)

    def jsonify(self, obj: Any):
        return JSONResponse(content=obj)

    def serve_component_suites(
        self,
        dash_app: Dash,
        package_name: str,
        fingerprinted_path: str,
        request: Request,
    ):

        path_in_pkg, has_fingerprint = check_fingerprint(fingerprinted_path)
        _validate.validate_js_path(dash_app.registered_paths, package_name, path_in_pkg)
        extension = "." + path_in_pkg.split(".")[-1]
        mimetype = mimetypes.types_map.get(extension, "application/octet-stream")
        package = sys.modules[package_name]
        dash_app.logger.debug(
            "serving -- package: %s[%s] resource: %s => location: %s",
            package_name,
            package.__version__,
            path_in_pkg,
            package.__path__,
        )
        data = pkgutil.get_data(package_name, path_in_pkg)
        headers = {}
        if has_fingerprint:
            headers["Cache-Control"] = "public, max-age=31536000"
            return StarletteResponse(content=data, media_type=mimetype, headers=headers)
        etag = hashlib.md5(data).hexdigest() if data else ""
        headers["ETag"] = etag
        if request.headers.get("if-none-match") == etag:
            return StarletteResponse(status_code=304)
        return StarletteResponse(content=data, media_type=mimetype, headers=headers)

    def setup_component_suites(self, dash_app: Dash):
        async def serve(request: Request, package_name: str, fingerprinted_path: str):
            return self.serve_component_suites(
                dash_app, package_name, fingerprinted_path, request
            )

        name = "_dash-component-suites/{package_name}/{fingerprinted_path:path}"
        dash_app._add_url(name, serve)  # pylint: disable=protected-access

    def _create_redirect_function(self, redirect_to):
        def _redirect():
            return RedirectResponse(url=redirect_to, status_code=301)

        return _redirect

    def add_redirect_rule(self, app, fullname, path):
        self.server.add_api_route(
            fullname,
            self._create_redirect_function(app.get_relative_path(path)),
            methods=["GET"],
            name=fullname,
            include_in_schema=False,
        )

    def serve_callback(self, dash_app: Dash):
        def _ndjson_response(marker):
            # pylint: disable=protected-access
            return StreamingResponse(
                marker_ndjson_aiter(
                    marker,
                    keepalive_seconds(dash_app._stream_keepalive_interval),
                ),
                media_type=STREAM_MIMETYPE,
                headers=dict(STREAM_HEADERS),
            )

        async def _dispatch(
            request: Request,
        ):  # pylint: disable=unused-argument,too-many-return-statements
            # pylint: disable=protected-access
            if "gzip" in request.headers.get("content-encoding", ""):
                body = decompress_payload(await self.request_adapter()._request.body())
            else:
                body = self.request_adapter().get_json()
            downlink = body.get("streamDownlink")
            if downlink is not None:
                connection_id = get_stream_connection_id()
                if connection_id is None or not dash_app.shared_storage_enabled:
                    return Response(status_code=403)
                return _ndjson_response(
                    async_downlink_marker(
                        dash_app.shared_storage,
                        connection_id,
                        downlink.get("from"),
                    )
                )
            cancel = body.get("streamCancel")
            if cancel is not None:
                # A tab closed while the shared downlink stays open for others:
                # stop its pump. Same connection-id rule as the downlink: a page
                # can only cancel its own streams.
                connection_id = (
                    get_stream_connection_id()
                    if dash_app.shared_storage_enabled
                    else None
                )
                if connection_id is None:
                    return Response(status_code=403)
                cancel_stream(
                    dash_app.shared_storage, connection_id, cancel["requestId"]
                )
                return JSONResponse(content=STREAM_CANCEL_ACK)
            cb_ctx = dash_app._initialize_context(
                body
            )  # pylint: disable=protected-access
            func = dash_app._prepare_callback(
                cb_ctx, body
            )  # pylint: disable=protected-access
            args = dash_app._inputs_to_vals(
                cb_ctx.inputs_list + cb_ctx.states_list
            )  # pylint: disable=protected-access
            ctx = copy_context()
            partial_func = dash_app._execute_callback(
                func, args, cb_ctx.outputs_list, cb_ctx
            )  # pylint: disable=protected-access
            response_data = ctx.run(partial_func)
            if inspect.iscoroutine(response_data):
                response_data = await response_data
            if isinstance(response_data, StreamedCallbackResponse):
                stream_conn = body.get("streamConnection")
                if stream_conn is not None:
                    # A streamConnection asserts "multiplex me": the connection
                    # id is derived from the signed end_id (never from the
                    # client), so a page can only publish to its own topic. An
                    # unverified connection is refused, never run some other way,
                    # so no frame reaches a topic without a valid token.
                    connection_id = (
                        get_stream_connection_id()
                        if dash_app.shared_storage_enabled
                        else None
                    )
                    if connection_id is None:
                        return Response(status_code=403)
                    spawn_async_pump(
                        dash_app.shared_storage,
                        connection_id,
                        stream_conn["requestId"],
                        response_data,
                    )
                    return cb_ctx.dash_response.set_response(data=to_json(STREAM_ACK))
                return _ndjson_response(response_data)
            return cb_ctx.dash_response.set_response(data=response_data)

        return _dispatch

    def register_timing_hooks(self, first_run: bool):
        if first_run:
            self._enable_timing = True

    def register_callback_api_routes(
        self, callback_api_paths: Dict[str, Callable[..., Any]]
    ):
        """
        Register callback API endpoints on the FastAPI app.
        Each key in callback_api_paths is a route, each value is a handler (sync or async).
        Accepts a JSON body (dict) and filters keys based on the handler's signature.
        """
        for path, handler in callback_api_paths.items():
            endpoint = f"dash_callback_api_{path}"
            route = path if path.startswith("/") else f"/{path}"
            methods = ["POST"]
            sig = inspect.signature(handler)
            param_names = list(sig.parameters.keys())

            def make_view_func(handler, param_names):
                async def view_func(_request: Request, body: dict = Body(...)):
                    kwargs = {
                        k: v
                        for k, v in body.items()
                        if k in param_names and v is not None
                    }
                    if inspect.iscoroutinefunction(handler):
                        result = await handler(**kwargs)
                    else:
                        result = handler(**kwargs)
                    return JSONResponse(content=result)

                return view_func

            self.server.add_api_route(
                route,
                make_view_func(handler, param_names),
                methods=methods,
                name=endpoint,
                include_in_schema=True,
            )

    def enable_compression(self) -> None:
        # pylint: disable=import-outside-toplevel,import-error
        from fastapi.middleware.gzip import (
            GZipMiddleware,
        )

        self.server.add_middleware(GZipMiddleware, minimum_size=500)

    def setup_backend(self, dash_app: Dash):
        # Add consolidated middleware for all Dash functionality
        self.server.add_middleware(
            DashMiddleware,
            dash_app=dash_app,
            dash_server=self,
            before_request_funcs=self._before_request_funcs,
            after_request_funcs=self._after_request_funcs,
            enable_timing=self._enable_timing,
        )

        # Add timing middleware separately if enabled (needs to modify response headers)
        if self._enable_timing:

            @self.server.middleware("http")
            async def timing_headers_middleware(request: Request, call_next):
                response = await call_next(request)
                timing_information = getattr(request.state, "timing_information", None)
                if timing_information is not None:
                    headers = MutableHeaders(response.headers)
                    for name, info in timing_information.items():
                        value = name
                        if info.get("desc") is not None:
                            value += f';desc="{info["desc"]}"'
                        if info.get("dur") is not None:
                            value += f";dur={info['dur']}"
                        headers.append("Server-Timing", value)
                return response

    async def _run_ws_hooks(
        self, hooks, websocket: "WebSocket", *args, default_reason: str = "Rejected"
    ) -> tuple | None:
        """Run WebSocket hooks and return rejection tuple or None if all pass.

        Args:
            hooks: List of hooks to run
            websocket: The WebSocket connection
            *args: Additional arguments to pass to hooks
            default_reason: Default reason if hook returns False

        Returns:
            None if all hooks pass, or (code, reason) tuple for rejection
        """
        for hook in hooks:
            try:
                result = hook(websocket, *args)
                if inspect.iscoroutine(result):
                    result = await result
                if result is False:
                    return (4001, default_reason)
                if isinstance(result, tuple) and len(result) == 2:
                    return result
            except Exception:  # pylint: disable=broad-exception-caught
                return (4001, "Authentication error")
        return None

    def serve_websocket_callback(self, dash_app: "Dash"):
        """Set up the WebSocket endpoint for callback handling.

        Uses thread pool executor for callback execution with janus queues
        for async/sync communication between main loop and worker threads.

        Args:
            dash_app: The Dash application instance
        """
        # pylint: disable=too-many-statements,too-many-locals,too-many-branches
        ws_path = dash_app.config.routes_pathname_prefix + "_dash-ws-callback"

        # Get allowed origins from dash app config
        allowed_origins = getattr(
            dash_app, "_websocket_allowed_origins", []
        )  # pylint: disable=protected-access

        def validate_origin(origin: str | None, host: str | None) -> str | None:
            """Validate WebSocket origin. Returns error message or None if valid."""
            if not origin:
                return "Origin header required"
            if origin in allowed_origins:
                return None  # Explicitly allowed
            if not host:
                return "Origin not allowed"
            # Check same-origin
            origin_host = urlparse(origin).netloc
            if origin_host != host:
                return "Origin not allowed"
            return None

        async def websocket_handler(websocket: WebSocket):
            # Validate Origin header to prevent Cross-Site WebSocket Hijacking
            origin = websocket.headers.get("origin")
            host = websocket.headers.get("host")
            error = validate_origin(origin, host)
            if error:
                await websocket.close(code=4003, reason=error)
                return

            # Call websocket_connect hooks (before accept)
            # pylint: disable=protected-access
            rejection = await self._run_ws_hooks(
                dash_app._hooks.get_hooks("websocket_connect"),
                websocket,
                default_reason="Connection rejected",
            )
            if rejection:
                await websocket.close(code=rejection[0], reason=rejection[1])
                return

            await websocket.accept()

            # The connection's event loop, used to dispatch async callbacks as
            # tasks and to resolve get_props futures.
            loop = asyncio.get_running_loop()

            # Create janus queue for outbound messages (main loop context)
            outbound_queue: janus.Queue[str] = janus.Queue()
            # Track pending get_props requests. Values are queue.Queue (threadpool /
            # sync path) or asyncio.Future (event-loop / async path).
            pending_get_props: Dict[str, queue.Queue | asyncio.Future] = {}
            # Shutdown event to signal connection closure to worker threads
            shutdown_event = threading.Event()
            # Sync callbacks run on a shared thread pool executor (async callbacks
            # run directly on the event loop). A single bounded pool caps the total
            # worker-thread count regardless of how many connections are open.
            executor = self.get_callback_executor(
                getattr(dash_app, "_websocket_max_workers", 4)
            )
            # Track pending callbacks: concurrent.futures.Future (sync/threadpool)
            # or asyncio.Task (async/event-loop).
            pending_callbacks: Dict[
                str, concurrent.futures.Future | asyncio.Future
            ] = {}

            # Start sender task to drain outbound queue (sends pre-serialized text)
            # pylint: disable=protected-access
            batch_delay = getattr(dash_app, "_websocket_batch_delay", 0.005)
            sender_task = asyncio.create_task(
                run_ws_sender(websocket.send_text, outbound_queue, batch_delay)
            )

            try:
                # The sender task may have already seen the disconnect, and
                # receive_json then raises RuntimeError, not WebSocketDisconnect.
                while websocket.application_state == WebSocketState.CONNECTED:
                    message = await websocket.receive_json()

                    # Call websocket_message hooks
                    rejection = await self._run_ws_hooks(
                        dash_app._hooks.get_hooks("websocket_message"),
                        websocket,
                        message,
                        default_reason="Message rejected",
                    )
                    if rejection:
                        if websocket.application_state == WebSocketState.CONNECTED:
                            await websocket.close(
                                code=rejection[0], reason=rejection[1]
                            )
                        return

                    msg_type = message.get("type")

                    if msg_type == "callback_request":
                        request_id = message.get("requestId")
                        renderer_id = message.get("rendererId", "")
                        payload = message.get("payload", {})

                        # Validate that the callback is allowed to use WebSocket transport
                        # pylint: disable=protected-access
                        _validate.validate_websocket_callback_request(
                            payload.get("output"),
                            dash_app.callback_map,
                            dash_app._websocket_callbacks,
                        )

                        # Async callbacks (incl. persistent ones) run as tasks on
                        # the event loop; sync callbacks go to the threadpool.
                        # pylint: disable=protected-access
                        cb_spec = dash_app.callback_map.get(payload.get("output"), {})
                        is_async = inspect.iscoroutinefunction(cb_spec.get("callback"))

                        # Create WebSocket callback instance. The loop is passed only
                        # for the async path so get_prop awaits instead of blocking.
                        ws_cb = DashWebsocketCallback(
                            pending_get_props,
                            renderer_id,
                            outbound_queue,
                            shutdown_event,
                            loop if is_async else None,
                        )

                        done_handler = make_callback_done_handler(
                            outbound_queue,
                            pending_callbacks,
                            request_id,
                            renderer_id,
                            shutdown_event,
                        )
                        stream_emitter = make_stream_frame_emitter(
                            outbound_queue,
                            request_id,
                            renderer_id,
                            shutdown_event,
                        )

                        if is_async:
                            task = asyncio.create_task(
                                run_callback_on_loop(
                                    dash_app,
                                    payload,
                                    ws_cb,
                                    FastAPIResponseAdapter(),
                                    stream_emitter,
                                )
                            )
                            task.add_done_callback(done_handler)
                            pending_callbacks[request_id] = task
                        else:
                            # Submit callback to executor
                            future = run_callback_in_executor(
                                executor,
                                dash_app,
                                payload,
                                ws_cb,
                                FastAPIResponseAdapter(),
                                stream_emitter,
                            )
                            # Set up done callback to send response
                            future.add_done_callback(done_handler)
                            pending_callbacks[request_id] = future

                    elif msg_type == "get_props_response":
                        # Resolve the waiting future (async path) or queue (thread
                        # path) for this request (non-blocking).
                        request_id = message.get("requestId")
                        pending = pending_get_props.get(request_id)
                        if isinstance(pending, asyncio.Future):
                            if not pending.done():
                                pending.set_result(message.get("payload"))
                        elif pending is not None:
                            pending.put_nowait(message.get("payload"))

                    elif msg_type == "heartbeat":
                        outbound_queue.sync_q.put_nowait('{"type": "heartbeat_ack"}')

            except WebSocketDisconnect:
                pass  # Clean disconnect
            finally:
                await shutdown_ws_connection(
                    shutdown_event,
                    pending_get_props,
                    pending_callbacks,
                    outbound_queue,
                    sender_task,
                )

        self.server.add_api_websocket_route(ws_path, websocket_handler)


class FastAPIRequestAdapter(RequestAdapter):
    def __init__(self):
        self._request: Request = get_current_request()
        super().__init__()

    def __call__(self):
        self._request = get_current_request()
        return self

    @property
    def context(self):
        if self._request is None:
            raise RuntimeError("No active request in context")

        return self._request.state

    @property
    def root(self):
        return str(self._request.base_url)

    @property
    def args(self):
        return self._request.query_params

    @property
    def is_json(self):
        return self._request.headers.get("content-type", "").startswith(
            "application/json"
        )

    @property
    def cookies(self):
        return self._request.cookies

    @property
    def headers(self):
        return self._request.headers

    @property
    def full_path(self):
        return str(self._request.url)

    @property
    def url(self):
        return str(self._request.url)

    @property
    def remote_addr(self):
        client = getattr(self._request, "client", None)
        return getattr(client, "host", None)

    @property
    def origin(self):
        return self._request.headers.get("origin")

    @property
    def path(self):
        return self._request.url.path

    async def _get_json(self, request: Request = None):
        req = self._request
        if not hasattr(req.state, "json_body"):
            req.state.json_body = await request.json()
        return req.state.json_body

    def get_json(self):
        if not hasattr(self, "_request") or self._request is None:
            self._request = get_current_request()
        return self._request.state.json_body
