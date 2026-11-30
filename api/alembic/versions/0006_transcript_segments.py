"""Store committed transcript segments."""
from alembic import op
import sqlalchemy as sa

revision = "0006_transcript_segments"
down_revision = "0005_transcription_stream_index"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("transcript_segments",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stream_id", sa.String(128), nullable=False),
        sa.Column("speaker", sa.Text()),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("start", sa.Float(), nullable=False),
        sa.Column("end", sa.Float(), nullable=False),
        sa.Column("observed", sa.DateTime(timezone=True), nullable=False))
    for column in ("meeting_id", "observed"):
        op.create_index("ix_transcript_segments_" + column, "transcript_segments", [column])


def downgrade():
    op.drop_table("transcript_segments")
