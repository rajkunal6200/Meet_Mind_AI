"""
Tests for application configuration.
"""

import os

import pytest
from pydantic import ValidationError

from app.core.config import Settings


class TestSettings:
    """Tests for the Settings model and validation logic."""

    def test_app_name(self) -> None:
        from app.core.config import settings
        assert settings.APP_NAME == "MeetMind AI"

    def test_api_v1_prefix(self) -> None:
        from app.core.config import settings
        assert settings.API_V1_PREFIX == "/api/v1"

    def test_database_url_is_assembled(self) -> None:
        from app.core.config import settings
        assert settings.DATABASE_URL is not None
        assert "postgresql+asyncpg" in str(settings.DATABASE_URL)

    def test_redis_url_is_assembled(self) -> None:
        from app.core.config import settings
        assert settings.REDIS_URL is not None
        assert "redis://" in str(settings.REDIS_URL)

    def test_environment_is_development(self) -> None:
        from app.core.config import settings
        assert settings.ENVIRONMENT == "development"
        assert settings.is_development is True
        assert settings.is_production is False

    def test_allowed_origins_defaults(self) -> None:
        from app.core.config import settings
        assert isinstance(settings.ALLOWED_ORIGINS, list)
        assert len(settings.ALLOWED_ORIGINS) > 0

    def test_deepgram_defaults_do_not_require_credentials(self) -> None:
        from app.core.config import settings
        assert settings.DEEPGRAM_API_KEY == ""
        assert settings.DEEPGRAM_MODEL == "nova-3"
        assert settings.DEEPGRAM_SAMPLE_RATE == 16000
        assert settings.DEEPGRAM_LANGUAGE == "en"
        assert settings.DEEPGRAM_DIARIZATION_ENABLED is False

    def test_local_transcription_is_the_safe_default_without_api_credentials(self) -> None:
        configured = Settings(
            _env_file=None,
            SECRET_KEY="test-secret-key",
            POSTGRES_PASSWORD="test-database-password",
        )
        assert configured.TRANSCRIPTION_PROVIDER == "local"
        assert configured.LOCAL_STT_ENABLED is True
        assert configured.LOCAL_STT_ENGINE == "whisperlive"
        assert configured.LOCAL_STT_SERVER_URL == "ws://localhost:9090"
        assert configured.LOCAL_STT_MODEL == "tiny"
        assert configured.LOCAL_STT_LANGUAGE is None
        assert configured.LOCAL_STT_VAD_ENABLED is True
        assert configured.DEEPGRAM_API_KEY == ""

    def test_local_transcription_settings_are_validated(self) -> None:
        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                SECRET_KEY="test-secret-key",
                POSTGRES_PASSWORD="test-database-password",
                LOCAL_STT_SERVER_URL="https://localhost:9090",
            )
        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                SECRET_KEY="test-secret-key",
                POSTGRES_PASSWORD="test-database-password",
                LOCAL_STT_READY_TIMEOUT_SECONDS=0,
            )
        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                SECRET_KEY="test-secret-key",
                POSTGRES_PASSWORD="test-database-password",
                LOCAL_STT_MODEL="sml",
            )
        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                SECRET_KEY="test-secret-key",
                POSTGRES_PASSWORD="test-database-password",
                LOCAL_STT_LANGUAGE="not a language tag",
            )
