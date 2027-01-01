"""JSON-RPC 2.0 over the shared daemon's WebSocket control socket.

One connection carries every thread, so the reader loop must never block:
server-to-client requests (approvals, questions) wait on a human and are
therefore dispatched into their own tasks, exactly as the per-session
app-server client does.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

from websockets.asyncio.client import ClientConnection
from websockets.exceptions import ConnectionClosed

from ....errors import RcError
from ....jsontext import loads
from ....logging_setup import logger
from ..errors import CodexError
from ..provenance import DAEMON_CLIENT_NAME
from .server_process import goes_on_without_us
from .transport import open_connection

log = logger("rc_client.codex.daemon")

REQUEST_TIMEOUT = 60.0
HANDSHAKE_TIMEOUT = 15.0
RECONNECT_MIN = 1.0
RECONNECT_MAX = 30.0

# What the daemon tells every client about a thread when one of them resumes it, once each time and
# right behind the reply. A goal that moves on in a turn is told the same way, with the turn's id.
GOAL_NOTICES = frozenset({"thread/goal/cleared", "thread/goal/updated"})

NotificationHandler = Callable[[str, dict[str, Any]], Awaitable[None]]
ServerRequestHandler = Callable[[Any, str, dict[str, Any]], Awaitable[dict[str, Any]]]
ConnectedHandler = Callable[[], Awaitable[None]]


def is_a_joining(method: str, params: dict[str, Any]) -> bool:
    """Whether a notice says that a client has just come to a thread."""
    return method in GOAL_NOTICES and params.get("turnId") is None


class NoReply(Exception):
    """Raised by a request handler that must leave the request unanswered.

    The daemon sends a thread's request to every client subscribed to it, and the
    first reply of any kind settles it, an error included. A client that is not
    the one meant to answer therefore says nothing at all: its refusal would be
    the answer the others never got to give.
    """


def initialize_params(version: str) -> dict[str, Any]:
    """Initialize the connection with the device's stable client identity."""
    return {
        "clientInfo": {
            "name": DAEMON_CLIENT_NAME,
            "title": DAEMON_CLIENT_NAME,
            "version": version,
        },
        "capabilities": {"experimentalApi": True},
    }


class DaemonClient:
    """A reconnecting client for one shared Codex app-server daemon."""

    def __init__(
        self,
        version: str,
        *,
        on_notification: NotificationHandler,
        on_request: ServerRequestHandler,
        on_connected: ConnectedHandler | None = None,
        socket: Path | None = None,
    ) -> None:
        self._version = version
        self._on_notification = on_notification
        self._on_request = on_request
        self._on_connected = on_connected
        self._socket = socket
        self._connection: ClientConnection | None = None
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._next_id = 1
        # How many notices of this client's own `thread/resume` requests are still to come.
        self._resuming: Counter[str] = Counter()
        self._reader: asyncio.Task[None] | None = None
        self._supervisor: asyncio.Task[None] | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self._stopping = asyncio.Event()
        self._listening = True
        self._ready = asyncio.Event()
        # Whether the server last reached runs on when this client's own service stops (A86).
        self.outlives_us = False
        # When the connection went down, on the monotonic clock, while it is down.
        self.down_since: float | None = None
        # How many connections there have been. What one was subscribed to, the next one is not.
        self.connections = 0

    # ------------------------------------------------------------- lifecycle

    @property
    def connected(self) -> bool:
        return self._connection is not None and self._ready.is_set()

    async def start(self) -> dict[str, Any]:
        """Connect and handshake once, then keep the connection up in the background.

        The first attempt is the caller's mode decision, so its failure is
        raised rather than retried: no daemon means the fallback path.
        """
        info = await self._connect()
        self._supervisor = asyncio.create_task(self._supervise())
        return info

    def stop_listening(self) -> None:
        """Take in nothing more that the daemon says by itself, and dial no other one (A86).

        The client is stopping. What was asked is still answered, and what the daemon says from
        here on is for the next client to fetch.
        """
        self._listening = False
        self._stopping.set()

    @property
    def handling(self) -> bool:
        """Whether something the daemon said is still being worked on."""
        return bool(self._tasks)

    async def cut_off(self) -> None:
        """End the work on what the daemon said, as far as it has come."""
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def close(self) -> None:
        self._stopping.set()
        if self._supervisor is not None:
            self._supervisor.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._supervisor
            self._supervisor = None
        await self._teardown()

    async def _connect(self) -> dict[str, Any]:
        connection = await open_connection(self._socket)
        self.outlives_us = goes_on_without_us(connection)
        self._connection = connection
        self.connections += 1
        self._ready.set()
        self._reader = asyncio.create_task(self._read_loop(connection))
        try:
            info = await self.request(
                "initialize", initialize_params(self._version), timeout=HANDSHAKE_TIMEOUT
            )
            await self.notify("initialized", {})
        except Exception:
            await self._teardown()
            raise
        self.down_since = None
        log.info("attached to the shared codex daemon", codex_home=str(info.get("codexHome") or ""))
        return info

    async def _teardown(self) -> None:
        self._ready.clear()
        if self._reader is not None:
            self._reader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reader
            self._reader = None
        for task in list(self._tasks):
            task.cancel()
        self._tasks.clear()
        self._fail_pending("the codex daemon connection closed")
        connection, self._connection = self._connection, None
        if connection is not None:
            with contextlib.suppress(Exception):
                await connection.close()

    async def _supervise(self) -> None:
        """Reconnect with backoff for as long as the client is wanted.

        Nothing dials again once this has ended, so no attempt may end it, however it fails: a
        daemon that exits between taking the connection and answering on it raises an error of the
        WebSocket library's own.
        """
        delay = RECONNECT_MIN
        while not self._stopping.is_set():
            reader = self._reader
            if reader is not None:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await reader
            if self._stopping.is_set():
                return
            await self._teardown()
            await asyncio.sleep(delay)
            if self._stopping.is_set():
                return
            try:
                await self._connect()
            except Exception as exc:
                delay = min(delay * 2, RECONNECT_MAX)
                log.warning("codex daemon reconnect failed", error=str(exc)[:200])
                continue
            delay = RECONNECT_MIN
            if self._on_connected is not None and self._listening:
                self._spawn(self._on_connected())

    # ---------------------------------------------------------------- frames

    async def _send(self, payload: dict[str, Any]) -> None:
        connection = self._connection
        if connection is None:
            raise RcError("agent_unavailable", "the codex daemon is not connected")
        try:
            await connection.send(json.dumps(payload, ensure_ascii=False))
        except (ConnectionClosed, OSError) as exc:
            raise RcError("agent_unavailable", "the codex daemon connection dropped") from exc

    async def notify(self, method: str, params: dict[str, Any]) -> None:
        await self._send({"jsonrpc": "2.0", "method": method, "params": params})

    async def request(
        self, method: str, params: dict[str, Any], timeout: float = REQUEST_TIMEOUT
    ) -> dict[str, Any]:
        request_id = self._next_id
        self._next_id += 1
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            with self._notice_of_own_resume(method, params):
                await self._send(
                    {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
                )
                return await asyncio.wait_for(future, timeout=timeout)
        except TimeoutError as exc:
            raise RcError("timeout", f"codex {method} timed out") from exc
        finally:
            self._pending.pop(request_id, None)

    @contextlib.contextmanager
    def _notice_of_own_resume(self, method: str, params: dict[str, Any]) -> Iterator[None]:
        """Count on the notice that a `thread/resume` of this client brings, unless it fails.

        Nobody is told of one that was refused, and of one without an answer perhaps never. A notice
        that comes for it all the same reads as somebody else's, and that ends no window (A72).
        """
        if method != "thread/resume":
            yield
            return
        thread_id = str(params.get("threadId"))
        self._resuming[thread_id] += 1
        try:
            yield
        except BaseException:
            self._resuming[thread_id] = max(0, self._resuming[thread_id] - 1)
            raise

    async def respond(self, request_id: Any, result: dict[str, Any]) -> None:
        with contextlib.suppress(RcError):
            await self._send({"jsonrpc": "2.0", "id": request_id, "result": result})

    async def respond_error(self, request_id: Any, code: int, message: str) -> None:
        with contextlib.suppress(RcError):
            await self._send(
                {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
            )

    # ------------------------------------------------------------ read loop

    async def _read_loop(self, connection: ClientConnection) -> None:
        try:
            async for raw in connection:
                try:
                    message = loads(raw)
                except ValueError:
                    log.warning("dropping a malformed daemon frame", bytes=len(raw))
                    continue
                if isinstance(message, dict):
                    self._handle(message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("codex daemon reader stopped", error=str(exc)[:200])
        finally:
            self._ready.clear()
            if self.down_since is None:
                self.down_since = time.monotonic()
            self._fail_pending("the codex daemon connection closed")

    def _fail_pending(self, message: str) -> None:
        for future in self._pending.values():
            if not future.done():
                future.set_exception(RcError("agent_unavailable", message))
        self._pending.clear()
        self._resuming.clear()

    def _handle(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        message_id = message.get("id")
        if method is None:
            self._resolve(message_id, message)
            return
        if not self._listening:
            return
        params = message.get("params")
        params = params if isinstance(params, dict) else {}
        if message_id is None:
            if not self._comes_of_own_resume(str(method), params):
                self._spawn(self._on_notification(str(method), params))
            return
        self._spawn(self._serve(message_id, str(method), params))

    def _comes_of_own_resume(self, method: str, params: dict[str, Any]) -> bool:
        """Whether a notice says only that this client has resumed a thread."""
        thread_id = str(params.get("threadId"))
        if not is_a_joining(method, params) or self._resuming[thread_id] < 1:
            return False
        self._resuming[thread_id] -= 1
        return True

    def _resolve(self, message_id: Any, message: dict[str, Any]) -> None:
        try:
            key = int(message_id)
        except (TypeError, ValueError):
            return
        future = self._pending.pop(key, None)
        if future is None or future.done():
            return
        if "error" in message:
            error = message.get("error") or {}
            future.set_exception(
                CodexError(str(error.get("message") or "codex daemon error"), error.get("code"))
            )
            return
        result = message.get("result")
        future.set_result(result if isinstance(result, dict) else {})

    async def _serve(self, request_id: Any, method: str, params: dict[str, Any]) -> None:
        try:
            result = await self._on_request(request_id, method, params)
        except NoReply as exc:
            log.info(
                "leaving a codex daemon request unanswered", method=method, reason=str(exc)[:200]
            )
            return
        except Exception as exc:
            log.warning("codex daemon request handler failed", method=method)
            await self.respond_error(request_id, -32000, str(exc)[:200])
            return
        await self.respond(request_id, result)

    def _spawn(self, coro: Awaitable[Any]) -> None:
        task = asyncio.create_task(_swallow(coro))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


async def _swallow(coro: Awaitable[Any]) -> None:
    try:
        await coro
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("codex daemon background task failed")


async def handshake_ok(version: str, socket: Path | None = None) -> bool:
    """Whether the daemon actually answers, which is what `attach_ready` means.

    A socket file left behind by a dead daemon looks exactly like a live one, so
    nothing short of a completed handshake counts.
    """
    try:
        connection = await open_connection(socket)
    except Exception:
        return False
    try:
        probe = {"jsonrpc": "2.0", "id": 1, "method": "initialize"}
        await connection.send(json.dumps({**probe, "params": initialize_params(version)}))
        while True:
            raw = await asyncio.wait_for(connection.recv(), timeout=HANDSHAKE_TIMEOUT)
            message = loads(raw)
            if isinstance(message, dict) and message.get("id") == 1:
                return "result" in message
    except Exception:
        return False
    finally:
        with contextlib.suppress(Exception):
            await connection.close()
