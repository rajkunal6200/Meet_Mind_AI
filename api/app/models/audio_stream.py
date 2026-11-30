"""
AudioStream model: tracks metadata and status for live audio capture streams.
"""

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.audio_chunk_metadata import AudioChunkMetadata
    from app.models.meeting import Meeting
    from app.models.transcription_job import TranscriptionJob


class AudioStream(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Database representation of an active or concluded meeting audio stream."""

    __tablename__ = "audio_streams"

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("meetings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("meeting_sessions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Status: initializing, streaming, paused, stopped, error
    status: Mapped[str] = mapped_column(
        String(50), default="initializing", nullable=False, index=True
    )
    format: Mapped[str] = mapped_column(String(50), default="pcm16", nullable=False)
    sample_rate: Mapped[int] = mapped_column(Integer, default=16000, nullable=False)
    channels: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    total_chunks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    meeting: Mapped["Meeting"] = relationship("Meeting", back_populates="audio_streams")
    chunks: Mapped[list["AudioChunkMetadata"]] = relationship(
        "AudioChunkMetadata", back_populates="audio_stream", cascade="all, delete-orphan"
    )
    transcription_jobs: Mapped[list["TranscriptionJob"]] = relationship(
        "TranscriptionJob", back_populates="audio_stream", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<AudioStream id={self.id} meeting_id={self.meeting_id} status={self.status}>"
