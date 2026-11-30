"""
AudioChunkMetadata model: captures sequence and timing metadata for audio chunks.
Raw binary audio data is stored in object storage, never in PostgreSQL.
"""

from datetime import datetime, timezone
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.audio_stream import AudioStream


class AudioChunkMetadata(Base, UUIDPrimaryKeyMixin):
    """Metadata record for an individual chunk in an audio stream."""

    __tablename__ = "audio_chunk_metadata"

    stream_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audio_streams.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    timestamp_ms: Mapped[float] = mapped_column(Float, nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    is_dropped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    audio_stream: Mapped["AudioStream"] = relationship(
        "AudioStream", back_populates="chunks"
    )

    def __repr__(self) -> str:
        return f"<AudioChunkMetadata stream_id={self.stream_id} seq={self.sequence_number}>"
