"""
Tests for SQLAlchemy models metadata and schema definition.
"""

from app.models.meeting import Meeting
from app.models.refresh_token import RefreshToken
from app.models.user import User


class TestModelsMetadata:
    """Validate model table configurations and column definitions."""

    def test_user_table_name(self) -> None:
        assert User.__tablename__ == "users"

    def test_meeting_table_name(self) -> None:
        assert Meeting.__tablename__ == "meetings"

    def test_refresh_token_table_name(self) -> None:
        assert RefreshToken.__tablename__ == "refresh_tokens"

    def test_user_columns_exist(self) -> None:
        columns = {c.name for c in User.__table__.columns}
        assert "id" in columns
        assert "email" in columns
        assert "hashed_password" in columns
        assert "created_at" in columns
        assert "updated_at" in columns

    def test_meeting_columns_exist(self) -> None:
        columns = {c.name for c in Meeting.__table__.columns}
        assert "id" in columns
        assert "user_id" in columns
        assert "title" in columns
        assert "platform" in columns
        assert "status" in columns
        assert "summary" in columns
        assert "created_at" in columns
        assert "updated_at" in columns

    def test_refresh_token_columns_exist(self) -> None:
        columns = {c.name for c in RefreshToken.__table__.columns}
        assert "id" in columns
        assert "user_id" in columns
        assert "token_hash" in columns
        assert "family_id" in columns
        assert "is_revoked" in columns
        assert "expires_at" in columns
        assert "created_at" in columns
