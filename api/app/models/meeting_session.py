"""
MeetingSession model: tracks individual active connection attempts, bot lifecycles, and streaming status.
"""

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.meeting import Meeting
    from app.models.meeting_participant import MeetingParticipant


class MeetingSession(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Represents a specific live connection session to an online meeting."""

    __tablename__ = "meeting_sessions"

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("meetings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Status: connecting, active, paused, ended, failed
    session_status: Mapped[str] = mapped_column(
        String(50), default="connecting", nullable=False, index=True
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    provider_session_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, index=True
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    meeting: Mapped["Meeting"] = relationship("Meeting", back_populates="sessions")
    participants: Mapped[list["MeetingParticipant"]] = relationship(
        "MeetingParticipant", back_populates="session", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<MeetingSession id={self.id} meeting_id={self.meeting_id} status={self.session_status}>"
