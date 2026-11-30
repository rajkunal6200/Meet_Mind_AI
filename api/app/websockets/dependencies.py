"""WebSocket identity and meeting authorization using the existing JWT system."""

import uuid

from fastapi import WebSocket, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.models.meeting import Meeting
from app.models.user import User

TOKEN_PROTOCOL_PREFIX = "bearer."
APP_PROTOCOL = "meetmind.v1"


async def authenticate_meeting_websocket(
    websocket: WebSocket,
    meeting_id: uuid.UUID,
    db: AsyncSession,
) -> tuple[User, Meeting] | None:
    """Authenticate from a header or subprotocol; never accept client user IDs."""
    protocols = websocket.scope.get("subprotocols", [])
    token = None
    auth_header = websocket.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = next(
            (value[len(TOKEN_PROTOCOL_PREFIX):] for value in protocols if value.startswith(TOKEN_PROTOCOL_PREFIX)),
            None,
        )

    if APP_PROTOCOL not in protocols or not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Authentication required")
        return None

    claims = decode_access_token(token)
    if not claims or not claims.get("sub"):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid or expired token")
        return None
    try:
        user_id = uuid.UUID(str(claims["sub"]))
    except (ValueError, TypeError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token claims")
        return None

    user = (
        await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))
    ).scalar_one_or_none()
    if user is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="User inactive or not found")
        return None

    meeting = (
        await db.execute(select(Meeting).where(Meeting.id == meeting_id))
    ).scalar_one_or_none()
    if meeting is None:
        await websocket.close(code=4004, reason="Meeting not found")
        return None
    if meeting.user_id != user.id:
        await websocket.close(code=4003, reason="Forbidden")
        return None
    return user, meeting
