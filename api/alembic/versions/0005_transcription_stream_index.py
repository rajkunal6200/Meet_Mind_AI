"""Index transcription jobs by their source stream."""

from alembic import op

revision = "0005_transcription_stream_index"
down_revision = "0004_add_audio_streaming"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_transcription_jobs_stream_id", "transcription_jobs", ["stream_id"])


def downgrade() -> None:
    op.drop_index("ix_transcription_jobs_stream_id", table_name="transcription_jobs")
