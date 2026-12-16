"""Owner-elected, cross-process shared storage.

Every worker constructs a :class:`LocalSharedStorage`; on first use they race to
become the single *owner* by binding a stable address (AF_UNIX socket on POSIX,
TCP loopback on Windows). The winner hosts the authoritative :class:`StoreEngine`
and serves it; the losers become clients that connect to it. The bind itself is
the lease -- when the owner dies the address frees, and a client that finds it
gone re-elects (coming up cold, by design for the in-memory backend).

Because the owner holds the engine directly, a single-process deployment (its
own owner) pays no socket overhead at all; only extra worker processes proxy.
"""

import asyncio
import atexit
import contextlib
import errno
import hashlib
import json
import os
import secrets
import socket
import sys
import tempfile
import threading
import time
from typing import Any, Optional, Tuple

from ._codec import require_msgspec
from ._engine import DEFAULT_BUFFER, PollResult, StoreEngine
from ._persistence import _Persistence, default_store_dir
from ._transport import (
    EOF,
    OwnerServer,
    aabort,
    abort,
    aconnect_to_owner,
    arecv_frame,
    asend_frame,
    connect_to_owner,
    recv_frame,
    send_frame,
)
from .base import (
    BaseSharedStorage,
    SharedStorageError,
    SharedStorageGap,
    Subscription,
    check_topic_ttl,
)

_HAS_AF_UNIX = hasattr(socket, "AF_UNIX")
_CLIENT_POLL_TIMEOUT = 20.0  # long-poll cycle for remote subscribers
_OWNER_POLL_TIMEOUT = 1.0  # local poll cycle; short so close() stays responsive


def _default_namespace() -> str:
    raw = f"{os.getcwd()}|{sys.argv[0] if sys.argv else ''}".encode()
    return hashlib.sha1(raw).hexdigest()[:16]


def _file_id(path: str) -> Optional[Tuple[int, int, int]]:
    """Which file is at ``path``: a socket file taken over and rebound there
    is a different one, even on a reused inode (bind and chmod set ctime)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_dev, st.st_ino, st.st_ctime_ns


def _paths(namespace: str):
    base = os.path.join(tempfile.gettempdir(), f"dash-shared-{namespace}")
    return base + ".sock", base + ".addr"


def _tcp_port(namespace: str) -> int:
    h = int(hashlib.sha1(namespace.encode()).hexdigest(), 16)
    return 49152 + (h % (65535 - 49152))


def _write_advertisement(addr_path, family, address, token) -> None:
    payload = json.dumps(
        {
            "family": int(family),
            "address": address,
            "token": token,
            "pid": os.getpid(),
        }
    ).encode("utf-8")
    tmp = f"{addr_path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(payload)
    os.replace(tmp, addr_path)


def _read_advertisement(addr_path, retries=100, delay=0.05):
    for _ in range(retries):
        try:
            with open(addr_path, "rb") as f:
                data = json.loads(f.read().decode("utf-8"))
            family = data["family"]
            address = data["address"]
            if family == int(socket.AF_INET):
                address = tuple(address)  # json list -> (host, port)
            return family, address, data["token"]
        except (FileNotFoundError, ValueError, KeyError):
            time.sleep(delay)
    raise ConnectionError("shared-storage owner advertisement not found")


def _owner_alive(addr_path: str) -> bool:
    try:
        with open(addr_path, "rb") as f:
            pid = json.loads(f.read().decode("utf-8"))["pid"]
        os.kill(pid, 0)
    except PermissionError:
        return True  # the process exists, it is just not ours
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return True


def _unix_is_stale(path: str, addr_path: Optional[str] = None) -> bool:
    """Whether the socket file at ``path`` has no owner behind it. An owner
    too busy to accept is alive: taking its socket over would start a second,
    empty store."""
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(0.5)
    try:
        probe.connect(path)
        return False  # a live owner answered
    except FileNotFoundError:
        return True
    except ConnectionRefusedError:
        # Linux refuses only when nobody listens. macOS and the BSDs also
        # refuse when the backlog is full, so there the owner's process
        # decides.
        if sys.platform.startswith("linux") or addr_path is None:
            return True
        return not _owner_alive(addr_path)
    except OSError as exc:
        # Not a socket at all, or (a timeout, a full backlog) a busy owner.
        return exc.errno == errno.ENOTSOCK
    finally:
        probe.close()


def _try_bind(namespace: str, sock_path: str, addr_path: Optional[str] = None):
    """Try to become the owner. Returns (listen_sock, family, address) or None."""
    if _HAS_AF_UNIX:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.bind(sock_path)
        except OSError:
            if _unix_is_stale(sock_path, addr_path):
                try:
                    os.unlink(sock_path)
                    s.bind(sock_path)
                except OSError:
                    s.close()
                    return None
            else:
                s.close()
                return None
        os.chmod(sock_path, 0o600)
        # Listen now, not once the owner is ready to serve: a probe refused
        # while a starting owner recovers its data would take it for stale.
        s.listen(128)
        return s, socket.AF_UNIX, sock_path

    port = _tcp_port(namespace)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", port))
    except OSError:
        s.close()
        return None
    s.listen(128)
    return s, socket.AF_INET, ("127.0.0.1", port)


class _Coordinator:
    """Owns this worker's role (owner or client) and re-elects on owner loss."""

    # Long-poll cycle for remote subscribers, and how long a client waits on
    # the owner's answer (None: as long as it takes; a local owner that dies
    # closes its sockets).
    client_poll_timeout = _CLIENT_POLL_TIMEOUT
    recv_timeout: Optional[float] = None
    # How long a call keeps retrying while a new owner is found. Locally the
    # next owner is a bind away; a cluster needs a few probes to notice.
    failover_window = 0.0
    # TLS context for client connections to the owner (cluster only).
    client_ssl: Optional[Any] = None

    def __init__(
        self,
        namespace: str,
        buffer_size: int,
        mode: str = "memory",
        path: Optional[str] = None,
        flush_interval: float = 60.0,
    ):
        self._namespace = namespace
        self._buffer_size = buffer_size
        self._mode = mode
        self._path = path
        self._flush_interval = flush_interval
        self._sock_path, self._addr_path = _paths(namespace)
        self._lock = threading.RLock()
        self._role: Optional[str] = None
        self._engine: Optional[StoreEngine] = None
        self._server: Optional[OwnerServer] = None
        self._family: Optional[int] = None
        self._address: Any = None
        self._token: Optional[str] = None
        self._sock_id: Optional[Tuple[int, int, int]] = None

    @property
    def engine(self) -> Optional[StoreEngine]:
        return self._engine

    @property
    def token(self) -> Optional[str]:
        return self._token

    def ensure(self) -> None:
        if self._role is None:
            with self._lock:
                if self._role is None:
                    self._elect()

    def is_owner(self) -> bool:
        self.ensure()
        return self._role == "owner"

    def needs_election(self) -> bool:
        """Whether the next is_owner() may elect, which can block: asyncio
        callers run it in the executor then."""
        return self._role is None

    def owner_now(self) -> Optional[bool]:
        """is_owner() if it can answer without the lock or an election, so
        safe on an event loop; None otherwise."""
        if self.needs_election():
            return None
        return self._role == "owner"

    def _new_engine(self) -> StoreEngine:
        engine = StoreEngine(self._buffer_size)
        if self._mode != "memory":
            assert self._path is not None
            persistence = _Persistence(
                self._path, self._mode, self._flush_interval, engine
            )
            # Recover before serving (so clients see the restored state) and
            # before attaching (so restored keys are not re-marked dirty).
            persistence.recover()
            engine.attach_persistence(persistence)
            persistence.start()
        return engine

    def _elect(self) -> None:
        bound = _try_bind(self._namespace, self._sock_path, self._addr_path)
        if bound:
            listen_sock, family, address = bound
            token = secrets.token_hex(16)
            engine = None
            try:
                _write_advertisement(self._addr_path, family, address, token)
                engine = self._new_engine()
                server = OwnerServer(engine, listen_sock, token)
                server.start()
            except BaseException:
                # The socket already listens: left open, it would pass for a
                # live owner that never answers.
                listen_sock.close()
                if engine is not None:
                    engine.close()
                for path in (self._sock_path, self._addr_path):
                    with contextlib.suppress(OSError):
                        os.unlink(path)
                raise
            self._engine, self._server = engine, server
            self._family, self._address, self._token = family, address, token
            self._sock_id = (
                _file_id(address)
                if family == getattr(socket, "AF_UNIX", None)
                else None
            )
            self._role = "owner"
            # Best-effort cleanup of the socket/advertisement on clean exit; a
            # crash leaves them stale, which the next election self-heals.
            atexit.register(self.close)
        else:
            self._family, self._address, self._token = _read_advertisement(
                self._addr_path
            )
            self._role = "client"

    def _target(self):
        with self._lock:
            self.ensure()
            return self._family, self._address, self._token

    def _target_now(self):
        if not self._lock.acquire(  # pylint: disable=consider-using-with
            blocking=False
        ):
            return None
        try:
            if self._role is None:
                return None
            return self._family, self._address, self._token
        finally:
            self._lock.release()

    def connect(self) -> Tuple[socket.socket, str]:
        """A connection to the current owner, and the owner's token: the owner
        it belongs to, which may differ from the caller's last one."""
        family, address, token = self._target()
        assert family is not None and token is not None
        return (
            connect_to_owner(family, address, token, ssl_context=self.client_ssl),
            token,
        )

    async def aconnect(self):
        """Async :meth:`connect`. Another thread can hold the lock for a whole
        election, so wait for it in the executor, never on the loop."""
        target = self._target_now()
        if target is None:
            target = await asyncio.get_running_loop().run_in_executor(
                None, self._target
            )
        family, address, token = target
        streams = await aconnect_to_owner(
            family, address, token, ssl_context=self.client_ssl
        )
        return streams, token

    def on_owner_lost(self) -> None:
        """The owner became unreachable; re-elect (may promote us to owner)."""
        with self._lock:
            if self._role == "owner":
                return
            self._role = None
            self._elect()

    def close(self) -> None:
        with self._lock:
            if self._server is not None:
                self._server.close()
                if self._engine is not None:
                    # Triggers the persistence final flush (save-on-exit).
                    self._engine.close()
                self._unlink_own_files()
            self._role = None

    def _unlink_own_files(self) -> None:
        # Clients see the owner go before the final flush is done, and one may
        # have taken over by now: leave its socket and advertisement alone.
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError), open(
            self._addr_path, "rb"
        ) as f:
            if json.loads(f.read().decode("utf-8"))["token"] == self._token:
                os.unlink(self._addr_path)
        if self._sock_id is not None and _file_id(self._sock_path) == self._sock_id:
            with contextlib.suppress(OSError):
                os.unlink(self._sock_path)


class _LocalSubscription(Subscription):
    """A topic view that reads from the owner engine directly (owner role) or
    long-polls it over a dedicated connection (client role), resuming from its
    cursor on reconnect so no buffered message is missed.
    """

    def __init__(  # pylint: disable=too-many-arguments
        self, coord: _Coordinator, topic: str, start_seq: int, call, token
    ):
        self._coord = coord
        self._topic = topic
        self._cursor = start_seq
        self._call = call  # the storage's short request/response channel
        # The owner this cursor belongs to. Another owner numbers topics from
        # scratch, so reading on from this cursor there would be wrong.
        self._token = token
        self._conn: Optional[socket.socket] = None
        # Async (ASGI) client-role connection: reader/writer + its loop, so
        # close() from another thread can shut it via the loop.
        self._aconn: Optional[Tuple[asyncio.StreamReader, asyncio.StreamWriter]] = None
        self._aloop: Optional[asyncio.AbstractEventLoop] = None
        self._closed = threading.Event()

    def close(self) -> None:
        self._closed.set()
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass
        aconn, self._aconn = self._aconn, None
        if aconn is not None and self._aloop is not None:
            _reader, writer = aconn
            with contextlib.suppress(RuntimeError):
                self._aloop.call_soon_threadsafe(writer.close)

    def _check_owner(self, token: Optional[str] = None) -> None:
        if (token or self._coord.token) != self._token:
            raise SharedStorageGap(
                "shared-storage owner changed; buffered messages were lost"
            )

    def _poll_once(self, timeout: Optional[float] = None) -> PollResult:
        """One poll cycle. ``timeout`` overrides the role's long-poll default
        (``0`` never blocks)."""
        is_owner = self._coord.is_owner()
        self._check_owner()
        if is_owner:
            engine = self._coord.engine
            if engine is None or engine.closed:
                self._closed.set()  # owner gone -> end iteration, don't busy-loop
                return PollResult([], self._cursor, False)
            if timeout is None:
                timeout = _OWNER_POLL_TIMEOUT
            return engine.poll(self._topic, self._cursor, timeout)
        cycle = self._coord.client_poll_timeout
        # Longer waits than a cycle would outlast the client's receive
        # timeout; the caller polls again.
        return self._client_poll(cycle if timeout is None else min(timeout, cycle))

    def _client_poll(self, timeout: float) -> PollResult:
        for attempt in range(4):
            if self._closed.is_set():
                return PollResult([], self._cursor, False)
            if self._conn is None:
                prev_token = self._token
                try:
                    self._conn, token = self._coord.connect()
                    if token != self._token:
                        self._close_conn()
                        self._check_owner(token)
                except OSError as exc:
                    # Owner unreachable: brief retries to the same owner, then
                    # re-elect. A changed owner means its buffer is gone -> gap.
                    if attempt >= 2:
                        self._coord.on_owner_lost()
                        if self._coord.token != prev_token:
                            raise SharedStorageGap(
                                "shared-storage owner changed; buffered "
                                "messages were lost"
                            ) from exc
                    time.sleep(0.1 * (attempt + 1))
                    continue
            try:
                send_frame(
                    self._conn,
                    ["poll", self._topic, self._cursor, timeout],
                )
                resp = recv_frame(self._conn)
                if resp is EOF:
                    raise ConnectionError("owner closed the connection")
                status, val = resp
                if status == "err":
                    raise SharedStorageError(val)
                return PollResult(*val)
            except (OSError, EOFError, ConnectionError):
                self._close_conn()  # reconnect on the next attempt
        return PollResult([], self._cursor, False)

    def _close_conn(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass

    @staticmethod
    def _with_seq(res: PollResult):
        # Poll batches are contiguous, ending at last_seq, so each message's
        # sequence follows from its position.
        first = res.last_seq - len(res.messages) + 1
        for offset, message in enumerate(res.messages):
            yield first + offset, message

    def poll(self, timeout: float = 0.0):
        if timeout <= 0 and not self._coord.is_owner():
            # Non-blocking: a plain request on the worker's shared connection
            # to the owner, like get/set -- no dedicated socket (and no thread
            # on the owner) per poll. Blocking polls keep their own connection
            # so they don't hold the shared one.
            self._check_owner()
            res = PollResult(*self._call(["poll", self._topic, self._cursor, 0.0]))
            self._check_owner()
        else:
            res = self._poll_once(timeout)
        if res.gap:
            raise SharedStorageGap(f"replay buffer overran on topic {self._topic!r}")
        pairs = list(self._with_seq(res))
        self._cursor = res.last_seq
        return pairs

    def iter_with_seq(self):
        try:
            while not self._closed.is_set():
                res = self._poll_once()
                if res.gap:
                    raise SharedStorageGap(
                        f"replay buffer overran on topic {self._topic!r}"
                    )
                yield from self._with_seq(res)
                self._cursor = res.last_seq
        finally:
            self.close()

    def aiter_with_seq(self):
        return self._aiter_with_seq()

    async def _apoll_once(self) -> PollResult:
        """One long-poll cycle without leaving the event loop: the owner engine's
        ``apoll`` (owner role) or an asyncio-streams connection to the owner
        (client role) -- no executor thread per subscription either way."""
        is_owner = await _ais_owner(self._coord)
        self._check_owner()
        if is_owner:
            engine = self._coord.engine
            if engine is None or engine.closed:
                self._closed.set()
                return PollResult([], self._cursor, False)
            return await engine.apoll(self._topic, self._cursor, _OWNER_POLL_TIMEOUT)
        return await self._aclient_poll(self._coord.client_poll_timeout)

    async def _aclient_poll(self, timeout: float) -> PollResult:
        self._aloop = asyncio.get_running_loop()
        for attempt in range(4):
            if self._closed.is_set():
                return PollResult([], self._cursor, False)
            aconn = self._aconn
            if aconn is None:
                prev_token = self._token
                try:
                    aconn, token = await self._coord.aconnect()
                    if token != self._token:
                        with contextlib.suppress(Exception):
                            aconn[1].close()
                        self._check_owner(token)
                except (OSError, asyncio.TimeoutError) as exc:
                    if attempt >= 2:
                        await _aowner_lost(self._coord)
                        if self._coord.token != prev_token:
                            raise SharedStorageGap(
                                "shared-storage owner changed; buffered "
                                "messages were lost"
                            ) from exc
                    await asyncio.sleep(0.1 * (attempt + 1))
                    continue
                self._aconn = aconn
            reader, writer = aconn
            try:
                await asend_frame(writer, ["poll", self._topic, self._cursor, timeout])
                resp = await asyncio.wait_for(
                    arecv_frame(reader), self._coord.recv_timeout
                )
                if resp is EOF:
                    raise ConnectionError("owner closed the connection")
                status, val = resp
                if status == "err":
                    raise SharedStorageError(val)
                return PollResult(*val)
            except (OSError, EOFError, ConnectionError, asyncio.TimeoutError):
                with contextlib.suppress(Exception):
                    writer.close()
                self._aconn = None  # reconnect on the next attempt
        return PollResult([], self._cursor, False)

    async def _aiter_with_seq(self):
        try:
            while not self._closed.is_set():
                res = await self._apoll_once()
                if res.gap:
                    raise SharedStorageGap(
                        f"replay buffer overran on topic {self._topic!r}"
                    )
                for pair in self._with_seq(res):
                    yield pair
                self._cursor = res.last_seq
        finally:
            self.close()


async def _ais_owner(coord: _Coordinator) -> bool:
    """is_owner() without stalling the event loop: an election (a cluster
    waits on its peers) or the coordinator lock is waited on in the executor."""
    owner = coord.owner_now()
    if owner is None:
        owner = await asyncio.get_running_loop().run_in_executor(None, coord.is_owner)
    return owner


async def _aowner_lost(coord: _Coordinator) -> None:
    await asyncio.get_running_loop().run_in_executor(None, coord.on_owner_lost)


class _OwnerGone(ConnectionError):
    """This process stopped owning the store mid-call: retry on the new one."""


class _AsyncConn:
    """A client worker's asyncio-streams request/response channel to the owner,
    serialized by an asyncio.Lock (one request in flight per connection)."""

    def __init__(self, coord: _Coordinator):
        self._coord = coord
        self._streams = None
        self._token: Optional[str] = None
        self._lock: Optional[asyncio.Lock] = None

    async def call(self, req):
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            if self._streams is not None and self._token != self._coord.token:
                with contextlib.suppress(Exception):
                    self._streams[1].close()
                self._streams = None
            if self._streams is None:
                self._streams, self._token = await self._coord.aconnect()
            reader, writer = self._streams
            try:
                # An owner that stops reading would block drain() forever.
                await asyncio.wait_for(
                    asend_frame(writer, req), self._coord.recv_timeout
                )
                resp = await asyncio.wait_for(
                    arecv_frame(reader), self._coord.recv_timeout
                )
                if resp is EOF:
                    raise ConnectionError("owner closed the connection")
            except BaseException:
                # Cancelled included: the request may still be queued, and
                # its answer would reach the next call.
                with contextlib.suppress(Exception):
                    aabort(writer)
                self._streams = None
                raise
        status, val = resp
        if status == "err":
            raise SharedStorageError(val)
        return val


class LocalSharedStorage(BaseSharedStorage):
    """In-memory shared storage, elected to a single owner process per machine.

    Values and published messages must be JSON-compatible.

    ``mode`` controls durability of the key/value store (pub/sub is always
    transient):

    - ``"memory"`` (default): purely in-memory. If the owning process dies, a
      survivor re-elects with an empty store.
    - ``"persist"``: write-through to disk on every set/delete. A re-elected
      owner -- or a fresh run -- recovers the store, so data survives a crash.
    - ``"persist-reset"``: in-memory speed, flushed to disk every
      ``flush_interval`` seconds and on clean exit, and recovered on start; up to
      one interval of writes may be lost on an unclean crash.

    The persistent modes need the ``dash[shared_storage]`` extra (msgspec).
    ``path`` is the on-disk store directory for the persistent modes; it defaults
    to a per-namespace folder under the user cache directory. ``flush_interval``
    (seconds) only applies to ``"persist-reset"``.
    """

    _MODES = ("memory", "persist", "persist-reset")

    def __init__(
        self,
        namespace: Optional[str] = None,
        buffer_size: int = DEFAULT_BUFFER,
        mode: str = "memory",
        path: Optional[str] = None,
        flush_interval: float = 60.0,
    ):
        if mode not in self._MODES:
            raise SharedStorageError(
                f"invalid shared-storage mode {mode!r}; "
                f"expected one of {self._MODES}"
            )
        if mode == "persist-reset" and flush_interval <= 0:
            raise SharedStorageError(
                f"flush_interval must be positive, got {flush_interval!r}"
            )
        if mode != "memory":
            require_msgspec(f"LocalSharedStorage(mode={mode!r})")
        ns = namespace or _default_namespace()
        if mode != "memory" and path is None:
            path = default_store_dir(ns)
        self._coord = self._new_coordinator(ns, buffer_size, mode, path, flush_interval)
        self._conn: Optional[socket.socket] = None
        self._conn_token: Optional[str] = None
        self._conn_lock = threading.Lock()
        # Client role, asyncio callers: one asyncio-streams connection per
        # event loop (with its own asyncio.Lock), so a loop never blocks on the
        # sync connection or contends with request threads for it.
        self._aconns: "dict[asyncio.AbstractEventLoop, _AsyncConn]" = {}

    def _new_coordinator(  # pylint: disable=too-many-arguments
        self, namespace, buffer_size, mode, path, flush_interval
    ) -> "_Coordinator":
        return _Coordinator(namespace, buffer_size, mode, path, flush_interval)

    def start(self) -> None:
        self._coord.ensure()

    def close(self) -> None:
        with self._conn_lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except OSError:
                    pass
                self._conn = None
        self._coord.close()

    # --- key/value + publish (short request/response) ----------------------
    def _call(self, req):
        last_err: Optional[Exception] = None
        deadline = time.monotonic() + self._coord.failover_window
        attempt = 0
        while True:
            try:
                if self._coord.is_owner():
                    return self._local(req)
                return self._remote(req)
            except (OSError, EOFError, ConnectionError) as err:
                last_err = err
            attempt += 1
            if attempt >= 3 and time.monotonic() >= deadline:
                break
            self._coord.on_owner_lost()
            if attempt >= 3:
                time.sleep(0.2)
        raise SharedStorageError(f"shared-storage owner unreachable: {last_err}")

    def _local(self, req):
        engine = self._coord.engine
        if engine is None or engine.closed:
            raise _OwnerGone("this process stopped owning the store")
        result = self._apply(engine, req)
        if engine.closed:
            # Lost ownership while applying it: the write may be lost with the
            # old store, so the caller retries on the new owner.
            raise _OwnerGone("this process stopped owning the store")
        return result

    @staticmethod
    def _apply(engine: StoreEngine, req):  # pylint: disable=too-many-return-statements
        op = req[0]
        if op == "get":
            return engine.get(req[1], req[2])
        if op == "set":
            return engine.set(req[1], req[2], req[3] if len(req) > 3 else None)
        if op == "delete":
            return engine.delete(req[1])
        if op == "publish":
            return engine.publish(req[1], req[2], req[3] if len(req) > 3 else None)
        if op == "head":
            return engine.head_seq(req[1])
        raise ValueError(f"unknown op {op!r}")

    def _remote(self, req):
        with self._conn_lock:
            if self._conn is not None and self._conn_token != self._coord.token:
                try:
                    self._conn.close()
                except OSError:
                    pass
                self._conn = None
            if self._conn is None:
                self._conn, self._conn_token = self._coord.connect()
            try:
                send_frame(self._conn, req)
                resp = recv_frame(self._conn)
                if resp is EOF:
                    raise ConnectionError("owner closed the connection")
            except BaseException:
                abort(self._conn)
                self._conn = None
                raise
        status, val = resp
        if status == "err":
            raise SharedStorageError(val)
        return val

    def _aconn(self) -> _AsyncConn:
        loop = asyncio.get_running_loop()
        conn = self._aconns.get(loop)
        if conn is None:
            # Each asyncio.run() is a new loop: let go of the finished ones.
            for old in list(self._aconns):
                if old.is_closed():
                    self._aconns.pop(old, None)
            conn = self._aconns[loop] = _AsyncConn(self._coord)
        return conn

    async def _acall(self, req):
        last_err: Optional[Exception] = None
        deadline = time.monotonic() + self._coord.failover_window
        attempt = 0
        while True:
            try:
                if await _ais_owner(self._coord):
                    return self._local(req)
                return await self._aconn().call(req)
            except (OSError, EOFError, ConnectionError, asyncio.TimeoutError) as err:
                last_err = err
            attempt += 1
            if attempt >= 3 and time.monotonic() >= deadline:
                break
            await _aowner_lost(self._coord)
            if attempt >= 3:
                await asyncio.sleep(0.2)
        raise SharedStorageError(f"shared-storage owner unreachable: {last_err}")

    async def aget(self, key: str, default: Any = None) -> Any:
        return await self._acall(["get", key, default])

    async def aset(self, key: str, value: Any, ttl: Optional[float] = None) -> None:
        await self._acall(["set", key, value, ttl])

    async def adelete(self, key: str) -> None:
        await self._acall(["delete", key])

    async def apublish(
        self, topic: str, message: Any, ttl: Optional[float] = None
    ) -> None:
        check_topic_ttl(ttl)
        await self._acall(["publish", topic, message, ttl])

    def get(self, key: str, default: Any = None) -> Any:
        return self._call(["get", key, default])

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> None:
        self._call(["set", key, value, ttl])

    def delete(self, key: str) -> None:
        self._call(["delete", key])

    def publish(self, topic: str, message: Any, ttl: Optional[float] = None) -> None:
        check_topic_ttl(ttl)
        self._call(["publish", topic, message, ttl])

    def _head(self, topic: str) -> int:
        return self._call(["head", topic])

    def subscribe(self, topic: str, replay_from: Optional[int] = None) -> Subscription:
        self._coord.ensure()
        # Taken before the head: if the owner changes in between, the first
        # poll gaps instead of reading the new owner with the old one's cursor.
        token = self._coord.token
        start = replay_from if replay_from is not None else self._head(topic)
        return _LocalSubscription(self._coord, topic, start, self._call, token)
