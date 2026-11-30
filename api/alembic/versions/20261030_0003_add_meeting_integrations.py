"""add_meeting_integrations

Revision ID: 0003_add_meeting_integrations
Revises: 0002_add_refresh_tokens
Create Date: 2026-10-30 22:21:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0003_add_meeting_integrations"
down_revision: Union[str, None] = "0002_add_refresh_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Update meetings table: add external_meeting_id ───────────────────────
    op.add_column(
        "meetings",
        sa.Column("external_meeting_id", sa.String(length=255), nullable=True),
    )
    op.create_index(
        op.f("ix_meetings_external_meeting_id"),
        "meetings",
        ["external_meeting_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_meetings_platform"),
        "meetings",
        ["platform"],
        unique=False,
    )

    # ── Meeting Integrations Table ───────────────────────────────────────────
    op.create_table(
        "meeting_integrations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("access_token_enc", sa.Text(), nullable=False),
        sa.Column("refresh_token_enc", sa.Text(), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scopes", sa.Text(), nullable=True),
        sa.Column("provider_account_id", sa.String(length=255), nullable=True),
        sa.Column("provider_account_email", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(op.f("ix_meeting_integrations_user_id"), "meeting_integrations", ["user_id"], unique=False)
    op.create_index(op.f("ix_meeting_integrations_provider"), "meeting_integrations", ["provider"], unique=False)

    # ── Meeting Sessions Table ───────────────────────────────────────────────
    op.create_table(
        "meeting_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "meeting_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("meetings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("session_status", sa.String(length=50), server_default="connecting", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_session_id", sa.String(length=255), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(op.f("ix_meeting_sessions_meeting_id"), "meeting_sessions", ["meeting_id"], unique=False)
    op.create_index(op.f("ix_meeting_sessions_session_status"), "meeting_sessions", ["session_status"], unique=False)
    op.create_index(op.f("ix_meeting_sessions_provider_session_id"), "meeting_sessions", ["provider_session_id"], unique=False)

    # ── Meeting Participants Table ───────────────────────────────────────────
    op.create_table(
        "meeting_participants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "meeting_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("meetings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("meeting_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("external_user_id", sa.String(length=255), nullable=True),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("role", sa.String(length=50), server_default="attendee", nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_speaking", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_index(op.f("ix_meeting_participants_meeting_id"), "meeting_participants", ["meeting_id"], unique=False)
    op.create_index(op.f("ix_meeting_participants_session_id"), "meeting_participants", ["session_id"], unique=False)

    # ── Provider Events Table ────────────────────────────────────────────────
    op.create_table(
        "provider_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("event_id", sa.String(length=255), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column(
            "meeting_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("meetings.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("raw_payload", sa.Text(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(op.f("ix_provider_events_provider"), "provider_events", ["provider"], unique=False)
    op.create_index(op.f("ix_provider_events_event_id"), "provider_events", ["event_id"], unique=True)
    op.create_index(op.f("ix_provider_events_event_type"), "provider_events", ["event_type"], unique=False)
    op.create_index(op.f("ix_provider_events_meeting_id"), "provider_events", ["meeting_id"], unique=False)


def downgrade() -> None:
    op.drop_table("provider_events")
    op.drop_table("meeting_participants")
    op.drop_table("meeting_sessions")
    op.drop_table("meeting_integrations")
    op.drop_index(op.f("ix_meetings_platform"), table_name="meetings")
    op.drop_index(op.f("ix_meetings_external_meeting_id"), table_name="meetings")
    op.drop_column("meetings", "external_meeting_id")
