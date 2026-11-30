"""add_audio_streaming

Revision ID: 0004_add_audio_streaming
Revises: 0003_add_meeting_integrations
Create Date: 2026-10-30 22:55:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004_add_audio_streaming"
down_revision: Union[str, None] = "0003_add_meeting_integrations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── audio_streams table ───────────────────────────────────────────────────
    op.create_table(
        "audio_streams",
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
        sa.Column("status", sa.String(length=50), nullable=False, server_default="initializing"),
        sa.Column("format", sa.String(length=50), nullable=False, server_default="pcm16"),
        sa.Column("sample_rate", sa.Integer(), nullable=False, server_default="16000"),
        sa.Column("channels", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("total_chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("duration_seconds", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("storage_path", sa.String(length=500), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(op.f("ix_audio_streams_meeting_id"), "audio_streams", ["meeting_id"], unique=False)
    op.create_index(op.f("ix_audio_streams_session_id"), "audio_streams", ["session_id"], unique=False)
    op.create_index(op.f("ix_audio_streams_status"), "audio_streams", ["status"], unique=False)

    # ── audio_chunk_metadata table ────────────────────────────────────────────
    op.create_table(
        "audio_chunk_metadata",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "stream_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("audio_streams.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("timestamp_ms", sa.Float(), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("is_dropped", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(op.f("ix_audio_chunk_metadata_stream_id"), "audio_chunk_metadata", ["stream_id"], unique=False)
    op.create_index(op.f("ix_audio_chunk_metadata_sequence_number"), "audio_chunk_metadata", ["sequence_number"], unique=False)

    # ── transcription_jobs table ──────────────────────────────────────────────
    op.create_table(
        "transcription_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "meeting_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("meetings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "stream_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("audio_streams.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("provider", sa.String(length=50), nullable=False, server_default="mock"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="queued"),
        sa.Column("language", sa.String(length=10), nullable=False, server_default="en"),
        sa.Column("model", sa.String(length=100), nullable=False, server_default="nova-2"),
        sa.Column("transcript_text", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(op.f("ix_transcription_jobs_meeting_id"), "transcription_jobs", ["meeting_id"], unique=False)
    op.create_index(op.f("ix_transcription_jobs_status"), "transcription_jobs", ["status"], unique=False)


def downgrade() -> None:
    op.drop_table("transcription_jobs")
    op.drop_table("audio_chunk_metadata")
    op.drop_table("audio_streams")
