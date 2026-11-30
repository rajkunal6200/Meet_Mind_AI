"""
ProviderEvent model: stores raw and parsed webhook/lifecycle events for audit logging and idempotency protection.
"""

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.meeting import Meeting


class ProviderEvent(Base, UUIDPrimaryKeyMixin):
    """Event log from third-party meeting providers with deduplication/idempotency enforcement."""

    __tablename__ = "provider_events"

    provider: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    # Event ID / Idempotency Key (e.g. Zoom webhook event ID, Teams notification ID, or mock event UUID)
    event_id: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)

    meeting_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("meetings.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    raw_payload: Mapped[str] = mapped_column(Text, nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    meeting: Mapped["Meeting | None"] = relationship("Meeting", back_populates="events")

    def __repr__(self) -> str:
        return f"<ProviderEvent id={self.id} provider={self.provider} event_type={self.event_type}>"
