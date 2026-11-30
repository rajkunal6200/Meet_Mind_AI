"""Bounded asynchronous fan-out for authenticated meeting WebSocket clients."""

import asyncio
from dataclasses import dataclass, field
import uuid
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.core.logging import get_logger
from app.websockets.events import WebSocketEvent

logger = get_logger(__name__)

MAX_EVENT_BYTES = 64 * 1024


@dataclass
class _Connection:
    id: str
    websocket: WebSocket
    meeting_id: str
    user_id: str
    channel: str
    queue: asyncio.Queue[str] = field(default_factory=lambda: asyncio.Queue(maxsize=128))
    sender_task: asyncio.Task[None] | None = None
    closed: bool = False


class WebSocketConnectionManager:
    """Track clients and queue events without blocking audio or meeting work."""

    def __init__(
        self,
        *,
        max_connections_per_user: int = 8,
        max_connections_per_meeting: int = 40,
        queue_size: int = 128,
    ) -> None:
        self.max_connections_per_user = max_connections_per_user
        self.max_connections_per_meeting = max_connections_per_meeting
        self.queue_size = queue_size
        self._connections: dict[str, _Connection] = {}
        self._meeting_connections: dict[str, set[str]] = {}
        self._user_connections: dict[str, set[str]] = {}
        self._lock = asyncio.Lock()

    async def connect(
        self,
        websocket: WebSocket,
        *,
        meeting_id: str,
        user_id: str,
        channel: str = "status",
        subprotocol: str | None = "meetmind.v1",
    ) -> str | None:
        """Accept and register a client, rejecting excessive fan-out."""
        async with self._lock:
            meeting_clients = self._meeting_connections.get(meeting_id, set())
            user_clients = self._user_connections.get(user_id, set())
            if (
                len(meeting_clients) >= self.max_connections_per_meeting
                or len(user_clients) >= self.max_connections_per_user
            ):
                await websocket.close(code=1013, reason="Connection limit reached")
                return None

            connection_id = str(uuid.uuid4())
            connection = _Connection(
                id=connection_id,
                websocket=websocket,
                meeting_id=meeting_id,
                user_id=user_id,
                channel=channel,
                queue=asyncio.Queue(maxsize=self.queue_size),
            )
            try:
                await websocket.accept(subprotocol=subprotocol)
            except Exception:
                logger.info("WebSocket accept failed", meeting_id=meeting_id)
                return None

            self._connections[connection_id] = connection
            self._meeting_connections.setdefault(meeting_id, set()).add(connection_id)
            self._user_connections.setdefault(user_id, set()).add(connection_id)
            connection.sender_task = asyncio.create_task(
                self._sender(connection), name=f"ws_sender_{connection_id}"
            )
            return connection_id

    async def _sender(self, connection: _Connection) -> None:
        try:
            while not connection.closed:
                message = await connection.queue.get()
                try:
                    await connection.websocket.send_text(message)
                finally:
                    connection.queue.task_done()
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        except Exception as exc:
            logger.info("WebSocket send failed", meeting_id=connection.meeting_id, error=str(exc))
        finally:
            await self.disconnect(connection.id, close_socket=False)

    async def send_to_connection(self, connection_id: str, event: WebSocketEvent) -> bool:
        """Queue an event only when it belongs to the connection's meeting."""
        try:
            encoded = event.to_json()
        except (ValidationError, ValueError, TypeError):
            return False
        if len(encoded.encode("utf-8")) > MAX_EVENT_BYTES:
            return False

        connection = self._connections.get(connection_id)
        if not connection or connection.closed or event.meeting_id != connection.meeting_id:
            return False
        try:
            connection.queue.put_nowait(encoded)
            return True
        except asyncio.QueueFull:
            # Slow clients are removed rather than applying backpressure to audio.
            await self.disconnect(connection_id, close_socket=True, code=1013)
            return False

    async def broadcast_to_meeting(self, meeting_id: str, event: WebSocketEvent) -> int:
        """Queue an event for clients in the target meeting only."""
        if str(event.meeting_id) != str(meeting_id):
            return 0
        connection_ids = tuple(
            connection_id
            for connection_id in self._meeting_connections.get(str(meeting_id), ())
            if (connection := self._connections.get(connection_id)) is not None
            and connection.channel == "status"
        )
        results = await asyncio.gather(
            *(self.send_to_connection(cid, event) for cid in connection_ids),
            return_exceptions=True,
        )
        return sum(result is True for result in results)

    async def send_to_user(self, user_id: str, event: WebSocketEvent) -> int:
        """Queue an event to every active connection owned by a user."""
        connection_ids = tuple(self._user_connections.get(str(user_id), ()))
        results = await asyncio.gather(
            *(self.send_to_connection(cid, event) for cid in connection_ids),
            return_exceptions=True,
        )
        return sum(result is True for result in results)

    async def flush_connection(self, connection_id: str, timeout: float = 0.5) -> None:
        """Wait briefly for queued events, primarily before reporting a protocol error."""
        connection = self._connections.get(connection_id)
        if connection is None:
            return
        try:
            await asyncio.wait_for(connection.queue.join(), timeout=timeout)
        except asyncio.TimeoutError:
            pass

    async def disconnect(
        self,
        connection_id: str,
        *,
        close_socket: bool = True,
        code: int = 1000,
    ) -> None:
        """Idempotently stop sender and remove all indexes for a client."""
        async with self._lock:
            connection = self._connections.pop(connection_id, None)
            if connection is None or connection.closed:
                return
            connection.closed = True
            self._meeting_connections.get(connection.meeting_id, set()).discard(connection_id)
            self._user_connections.get(connection.user_id, set()).discard(connection_id)
            if not self._meeting_connections.get(connection.meeting_id):
                self._meeting_connections.pop(connection.meeting_id, None)
            if not self._user_connections.get(connection.user_id):
                self._user_connections.pop(connection.user_id, None)
            task = connection.sender_task

        if task and task is not asyncio.current_task() and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if close_socket:
            try:
                await connection.websocket.close(code=code)
            except Exception:
                pass

    async def close_all(self) -> None:
        """Close clients during application shutdown."""
        ids = tuple(self._connections)
        await asyncio.gather(*(self.disconnect(cid, code=1001) for cid in ids), return_exceptions=True)

    def connection_count(self, *, meeting_id: str | None = None) -> int:
        if meeting_id is None:
            return len(self._connections)
        return len(self._meeting_connections.get(str(meeting_id), ()))

    async def publish(self, event: WebSocketEvent | dict[str, Any]) -> int:
        """Validate application events before meeting scoped broadcast."""
        try:
            parsed = event if isinstance(event, WebSocketEvent) else WebSocketEvent.model_validate(event)
            # Enforce size and Pydantic validation even with no connected clients.
            encoded = parsed.to_json()
            if len(encoded.encode("utf-8")) > MAX_EVENT_BYTES:
                return 0
        except (ValidationError, ValueError, TypeError):
            logger.warning("Rejected invalid WebSocket event")
            return 0
        return await self.broadcast_to_meeting(parsed.meeting_id, parsed)


_websocket_manager: WebSocketConnectionManager | None = None


def get_websocket_manager() -> WebSocketConnectionManager:
    global _websocket_manager
    if _websocket_manager is None:
        _websocket_manager = WebSocketConnectionManager()
    return _websocket_manager
