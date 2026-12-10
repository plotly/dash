"""Socket transport for the owner-elected shared store.

A single owner process serves one :class:`StoreEngine` over a stream socket
(AF_UNIX where available, TCP loopback otherwise). Messages are length-prefixed:
a 4-byte big-endian length followed by a body encoded by ``_codec`` (msgspec
msgpack, or JSON without the ``dash[shared_storage]`` extra). The codec is
data-only: deserializing untrusted bytes off a socket is a remote-code-execution
hazard, so the transport carries only data. The channel is additionally gated by
a per-owner random token. Locally only same-host clients that read the owner's
advertisement file (written 0600) can attach; a cluster owner's socket is
reachable from the other replicas, so what a connection may do before it shows
the token is bounded in time, size and number.

The consequence is that stored values and published messages must be
JSON-serializable -- the same constraint as ``dcc.Store`` and callback outputs.

Requests are ``[op, *args]`` lists; responses are ``["ok", value]`` or
``["err", repr]``. Ops: get/set/delete/publish/head/poll -- a thin passthrough
to the engine. ``poll`` blocks server-side up to its timeout (one thread per
connection), which is what makes long-poll subscriptions cheap.
"""

import asyncio
import socket
import ssl
import struct
import sys
import threading
import time
from typing import Any, Callable, Optional, Set, Tuple

from ._codec import decode, encode

EOF = object()  # returned by recv_frame on a clean close
_HANDSHAKE_TIMEOUT = 5.0
# Connections that have not shown the token yet, and the largest frame one may
# send before it does.
_MAX_HANDSHAKES = 64
_MAX_TOKEN_FRAME = 1024
OK = ["ok", None]


def send_frame(sock: socket.socket, obj: Any) -> None:
    data = encode(obj)
    sock.sendall(struct.pack("!I", len(data)) + data)


def _recv_exactly(sock: socket.socket, n: int) -> Optional[bytes]:
    chunks = []
    remaining = n
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _shutdown(sock: socket.socket) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


class _Expiry:
    """Shuts ``sock`` down after the handshake timeout unless stopped first."""

    def __init__(self, sock: socket.socket):
        self._sock = sock
        self._lock = threading.Lock()
        self._done = False
        self._timer = threading.Timer(_HANDSHAKE_TIMEOUT, self._expire)
        self._timer.daemon = True
        self._timer.start()

    def _expire(self) -> None:
        with self._lock:
            if self._done:
                return
            self._done = True
        _shutdown(self._sock)

    def watch(self, sock: socket.socket) -> None:
        """Shut ``sock`` down instead: wrapping a socket in TLS detaches it,
        leaving nothing to shut down."""
        with self._lock:
            self._sock = sock
            expired = self._done
        if expired:
            _shutdown(sock)

    def stop(self) -> bool:
        """Whether it was stopped in time (the socket was not shut down)."""
        self._timer.cancel()
        with self._lock:
            if self._done:
                return False
            self._done = True
            return True


def recv_frame(sock: socket.socket, max_size: Optional[int] = None) -> Any:
    header = _recv_exactly(sock, 4)
    if header is None:
        return EOF
    (length,) = struct.unpack("!I", header)
    if max_size is not None and length > max_size:
        raise ValueError("frame too large")
    body = _recv_exactly(sock, length)
    if body is None:
        return EOF
    return decode(body)


async def asend_frame(writer: asyncio.StreamWriter, obj: Any) -> None:
    data = encode(obj)
    writer.write(struct.pack("!I", len(data)) + data)
    await writer.drain()


async def arecv_frame(reader: asyncio.StreamReader) -> Any:
    try:
        header = await reader.readexactly(4)
        (length,) = struct.unpack("!I", header)
        body = await reader.readexactly(length)
    except asyncio.IncompleteReadError:
        return EOF
    return decode(body)


class OwnerServer:
    """Serves one StoreEngine to client workers over ``listen_sock``.

    ``guard``, when given, is checked before every request; once it returns
    False the server drops the connection instead of answering, so a cluster
    owner that lost its term stops taking writes.
    """

    def __init__(
        self,
        engine,
        listen_sock: socket.socket,
        token: str,
        guard: Optional[Callable[[], bool]] = None,
        ssl_context: Optional[ssl.SSLContext] = None,
    ):
        self._engine = engine
        self._ssl = ssl_context
        self._sock = listen_sock
        self._token = token
        self._guard = guard
        self._closed = threading.Event()
        self._conns: Set[socket.socket] = set()
        self._conns_lock = threading.Lock()
        self._handshakes = threading.BoundedSemaphore(_MAX_HANDSHAKES)
        self._accept_thread = threading.Thread(
            target=self._accept_loop, name="dash-shared-owner", daemon=True
        )

    def start(self) -> None:
        self._sock.listen(128)
        self._accept_thread.start()

    def _accept_loop(self) -> None:
        while not self._closed.is_set():
            # Wait for a slot rather than turn a client away: a refused client
            # takes the owner for dead.
            if not self._handshakes.acquire(  # pylint: disable=consider-using-with
                timeout=0.5
            ):
                continue
            try:
                conn, _ = self._sock.accept()
            except OSError:
                self._handshakes.release()
                if self._closed.is_set():
                    break
                # Out of file descriptors or similar: an owner that stops
                # accepting still looks alive to its peers, so keep trying.
                time.sleep(0.1)
                continue
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _serving(self) -> bool:
        return not self._closed.is_set() and (self._guard is None or self._guard())

    def _handshake(self, conn: socket.socket):
        """The connection, TLS wrapped if need be, once it showed the token;
        None (and closed) otherwise."""
        # A socket timeout bounds each read, not the whole handshake: a client
        # dripping a byte at a time would keep its slot forever.
        expiry = _Expiry(conn)
        try:
            conn.settimeout(_HANDSHAKE_TIMEOUT)
            if self._ssl is not None:
                conn = self._ssl.wrap_socket(
                    conn, server_side=True, do_handshake_on_connect=False
                )
                expiry.watch(conn)
                conn.do_handshake()
            if recv_frame(conn, _MAX_TOKEN_FRAME) == self._token and expiry.stop():
                conn.settimeout(None)
                return conn
        except Exception:  # pylint: disable=broad-exception-caught
            pass  # garbage, a timeout, a failed TLS handshake
        finally:
            expiry.stop()
            self._handshakes.release()
        try:
            conn.close()
        except OSError:
            pass
        return None

    def _handle(self, conn: socket.socket) -> None:
        conn = self._handshake(conn)
        if conn is None:
            return
        with self._conns_lock:
            if self._closed.is_set():
                conn.close()
                return
            self._conns.add(conn)
        try:
            if not self._serving():
                return
            send_frame(conn, OK)
            while True:
                req = recv_frame(conn)
                if req is EOF or not self._serving():
                    break
                send_frame(conn, self._dispatch(req))
        except (OSError, EOFError, ValueError):
            pass
        finally:
            with self._conns_lock:
                self._conns.discard(conn)
            try:
                conn.close()
            except OSError:
                pass

    def _dispatch(self, req):  # pylint: disable=too-many-return-statements
        op = req[0]
        try:
            if op == "get":
                return ("ok", self._engine.get(req[1], req[2]))
            if op == "set":
                self._engine.set(req[1], req[2], req[3] if len(req) > 3 else None)
                return ("ok", None)
            if op == "delete":
                self._engine.delete(req[1])
                return ("ok", None)
            if op == "publish":
                ttl = req[3] if len(req) > 3 else None
                return ("ok", self._engine.publish(req[1], req[2], ttl))
            if op == "head":
                return ("ok", self._engine.head_seq(req[1]))
            if op == "poll":
                return ("ok", self._engine.poll(req[1], req[2], req[3]))
            return ("err", f"unknown op {op!r}")
        except Exception as err:  # pylint: disable=broad-exception-caught
            return ("err", repr(err))

    def close(self) -> None:
        self._closed.set()
        # close() alone does not wake a thread blocked in accept() on Linux,
        # and clients of a closed owner must notice now, not on their next
        # request.
        with self._conns_lock:
            conns = list(self._conns)
        for sock in [self._sock, *conns]:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        self._engine.close()


async def aconnect_to_owner(
    family: int,
    address,
    token: str,
    timeout: float = 5.0,
    ssl_context: Optional[ssl.SSLContext] = None,
) -> Tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Async counterpart of :func:`connect_to_owner` (asyncio streams). The
    timeout covers the handshake too: an owner that accepts but never answers
    must not hang the caller."""
    if family == getattr(socket, "AF_UNIX", None):
        opener = asyncio.open_unix_connection(address)
    else:
        host, port = address
        opener = asyncio.open_connection(host, port, ssl=ssl_context)
    reader, writer = await asyncio.wait_for(opener, timeout)
    try:
        await asyncio.wait_for(asend_frame(writer, token), timeout)
        ok = await asyncio.wait_for(arecv_frame(reader), timeout) == OK
    except BaseException:
        writer.close()
        raise
    if not ok:
        writer.close()
        raise ConnectionError("shared-storage owner rejected the handshake")
    return reader, writer


# l_onoff=1, l_linger=0: close() resets the connection and drops what is queued.
_ABORT_LINGER = struct.pack("HH" if sys.platform == "win32" else "ii", 1, 0)


def _drop_unsent(sock) -> None:
    try:
        if sock is not None and sock.family != getattr(socket, "AF_UNIX", None):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, _ABORT_LINGER)
    except OSError:
        pass


def abort(sock: socket.socket) -> None:
    """Close a connection to the owner that failed, dropping any request the
    kernel still holds. A plain close keeps retransmitting it, so after a
    partition heals the old owner would apply a write the caller has since
    retried on the new owner, over newer writes."""
    _drop_unsent(sock)
    try:
        sock.close()
    except OSError:
        pass


def aabort(writer: asyncio.StreamWriter) -> None:
    """``abort`` for an asyncio stream."""
    _drop_unsent(writer.get_extra_info("socket"))
    writer.transport.abort()


def connect_to_owner(
    family: int,
    address,
    token: str,
    timeout: float = 5.0,
    ssl_context: Optional[ssl.SSLContext] = None,
):
    """Open a client connection and complete the token handshake."""
    if family == getattr(socket, "AF_UNIX", None):
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        sock.connect(address)
    else:
        sock = socket.create_connection(tuple(address), timeout=timeout)
        if ssl_context is not None:
            sock = ssl_context.wrap_socket(sock)
    try:
        send_frame(sock, token)
        ok = recv_frame(sock) == OK
    except BaseException:
        sock.close()
        raise
    if not ok:
        sock.close()
        raise ConnectionError("shared-storage owner rejected the handshake")
    sock.settimeout(None)
    return sock
