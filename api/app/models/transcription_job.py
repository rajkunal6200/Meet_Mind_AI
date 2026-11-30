"""
TranscriptionJob model: records speech-to-text batch/stream results and metadata.
"""

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.audio_stream import AudioStream
    from app.models.meeting import Meeting


class TranscriptionJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Represents a speech-to-text processing job for a meeting stream."""

    __tablename__ = "transcription_jobs"

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("meetings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stream_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audio_streams.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Provider: deepgram, mock, whisper
    provider: Mapped[str] = mapped_column(String(50), default="mock", nullable=False)
    # Status: queued, streaming, completed, failed
    status: Mapped[str] = mapped_column(
        String(50), default="queued", nullable=False, index=True
    )
    language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    model: Mapped[str] = mapped_column(String(100), default="nova-2", nullable=False)

    transcript_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    meeting: Mapped["Meeting"] = relationship(
        "Meeting", back_populates="transcription_jobs"
    )
    audio_stream: Mapped["AudioStream | None"] = relationship(
        "AudioStream", back_populates="transcription_jobs"
    )

    def __repr__(self) -> str:
        return f"<TranscriptionJob id={self.id} meeting_id={self.meeting_id} status={self.status}>"
