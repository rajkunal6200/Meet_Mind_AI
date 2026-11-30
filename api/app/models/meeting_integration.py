"""
MeetingIntegration model: stores authorized third-party provider accounts (Zoom, Google Meet, Teams, Mock).
Plaintext OAuth tokens are NEVER stored — only encrypted via Fernet AES-128-CBC + HMAC-SHA256.
"""

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user import User


class MeetingIntegration(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Stores user connection to meeting platforms."""

    __tablename__ = "meeting_integrations"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )  # zoom, google_meet, microsoft_teams, mock

    # Encrypted OAuth credentials (never plaintext)
    access_token_enc: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Scopes granted during OAuth flow
    scopes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Account metadata
    provider_account_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    provider_account_email: Mapped[str | None] = mapped_column(String(255), nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="integrations")

    def __repr__(self) -> str:
        return f"<MeetingIntegration id={self.id} user_id={self.user_id} provider={self.provider}>"
