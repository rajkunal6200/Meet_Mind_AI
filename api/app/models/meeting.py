"""
Meeting database model using SQLAlchemy 2.0.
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
    from app.models.audio_stream import AudioStream
    from app.models.meeting_participant import MeetingParticipant
    from app.models.meeting_session import MeetingSession
    from app.models.provider_event import ProviderEvent
    from app.models.transcription_job import TranscriptionJob
    from app.models.user import User


class Meeting(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Meeting entity representing captured meetings from Zoom, Meet, Teams, Mock, etc."""

    __tablename__ = "meetings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    platform: Mapped[str] = mapped_column(
        String(50), default="custom", nullable=False, index=True
    )  # zoom, google_meet, microsoft_teams, youtube_live, mock, custom
    status: Mapped[str] = mapped_column(
        String(50), default="scheduled", nullable=False, index=True
    )  # scheduled, connecting, connected, recording, completed, disconnected, failed

    external_meeting_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, index=True
    )
    meeting_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    audio_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="meetings")
    sessions: Mapped[list["MeetingSession"]] = relationship(
        "MeetingSession", back_populates="meeting", cascade="all, delete-orphan"
    )
    participants: Mapped[list["MeetingParticipant"]] = relationship(
        "MeetingParticipant", back_populates="meeting", cascade="all, delete-orphan"
    )
    events: Mapped[list["ProviderEvent"]] = relationship(
        "ProviderEvent", back_populates="meeting", cascade="all, delete-orphan"
    )
    audio_streams: Mapped[list["AudioStream"]] = relationship(
        "AudioStream", back_populates="meeting", cascade="all, delete-orphan"
    )
    transcription_jobs: Mapped[list["TranscriptionJob"]] = relationship(
        "TranscriptionJob", back_populates="meeting", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Meeting id={self.id} title={self.title} platform={self.platform} status={self.status}>"
