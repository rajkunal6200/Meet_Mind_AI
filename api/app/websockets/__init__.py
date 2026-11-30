"""Authenticated, meeting scoped WebSocket channels."""

from app.websockets.manager import WebSocketConnectionManager, get_websocket_manager

__all__ = ["WebSocketConnectionManager", "get_websocket_manager"]
