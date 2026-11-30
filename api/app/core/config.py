"""
Application configuration using Pydantic Settings.
All settings are loaded from environment variables.
"""

from functools import lru_cache
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, PostgresDsn, RedisDsn, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ──────────────────────────────────────────────────────────
    MEETING_AI_PROVIDER: Literal["local", "ollama", "openai", "gemini"] = "ollama"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen3:4b"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    APP_NAME: str = "MeetMind AI"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    # ── Security ─────────────────────────────────────────────────────────────
    SECRET_KEY: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15  # Short-lived access tokens (15m)
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7     # Refresh tokens valid for 7 days
    ALGORITHM: str = "HS256"

    # ── CORS ─────────────────────────────────────────────────────────────────
    ALLOWED_ORIGINS_STR: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
        validation_alias=AliasChoices("ALLOWED_ORIGINS", "ALLOWED_ORIGINS_STR"),
    )

    @property
    def ALLOWED_ORIGINS(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS_STR.split(",") if o.strip()]

    # ── Database ─────────────────────────────────────────────────────────────
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "meetmind"
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str = "meetmind_db"

    DATABASE_URL: PostgresDsn | None = None

    @model_validator(mode="after")
    def assemble_db_url(self) -> "Settings":
        if self.DATABASE_URL is None:
            self.DATABASE_URL = PostgresDsn.build(
                scheme="postgresql+asyncpg",
                username=self.POSTGRES_USER,
                password=self.POSTGRES_PASSWORD,
                host=self.POSTGRES_SERVER,
                port=self.POSTGRES_PORT,
                path=self.POSTGRES_DB,
            )
        return self

    # ── Redis ─────────────────────────────────────────────────────────────────
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str | None = None
    REDIS_DB: int = 0

    REDIS_URL: RedisDsn | None = None

    @model_validator(mode="after")
    def assemble_redis_url(self) -> "Settings":
        if self.REDIS_URL is None:
            password_part = f":{self.REDIS_PASSWORD}@" if self.REDIS_PASSWORD else ""
            self.REDIS_URL = RedisDsn(
                f"redis://{password_part}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"
            )
        return self

    # ── Third-Party Meeting Provider Settings ─────────────────────────────────
    ZOOM_CLIENT_ID: str = ""
    ZOOM_CLIENT_SECRET: str = ""
    ZOOM_WEBHOOK_SECRET_TOKEN: str = ""

    GOOGLE_MEET_CLIENT_ID: str = ""
    GOOGLE_MEET_CLIENT_SECRET: str = ""

    TEAMS_CLIENT_ID: str = ""
    TEAMS_CLIENT_SECRET: str = ""
    TEAMS_TENANT_ID: str = "common"

    FRONTEND_URL: str = "http://localhost:5173"

    # ── Password Recovery Email ───────────────────────────────────────────────
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_STARTTLS: bool = True
    SMTP_FROM_EMAIL: str = ""
    SMTP_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0, le=120)

    # ── Real-Time Audio Streaming & Transcription (Phase 4) ───────────────────
    TRANSCRIPTION_PROVIDER: Literal["local", "mock", "deepgram"] = "local"
    LOCAL_STT_ENABLED: bool = True
    LOCAL_STT_ENGINE: Literal["whisperlive"] = "whisperlive"
    LOCAL_STT_SERVER_URL: str = "ws://localhost:9090"
    # `tiny` prioritizes CPU live latency; larger models trade speed for accuracy.
    LOCAL_STT_MODEL: str = "tiny"
    # Automatically detect multilingual speech unless a user selects a language.
    LOCAL_STT_LANGUAGE: str | None = None
    LOCAL_STT_VAD_ENABLED: bool = True
    LOCAL_STT_DIARIZATION_ENABLED: bool = False
    # Confirm phrases after fewer repeated partials to keep final text moving.
    LOCAL_STT_SAME_OUTPUT_THRESHOLD: int = Field(default=2, ge=0, le=20)
    # Word alignment adds work to each inference and is not required by the UI.
    LOCAL_STT_WORD_TIMESTAMPS: bool = False
    LOCAL_STT_CONNECT_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0, le=120)
    LOCAL_STT_READY_TIMEOUT_SECONDS: float = Field(default=120.0, gt=0, le=600)
    LOCAL_STT_SHUTDOWN_TIMEOUT_SECONDS: float = Field(default=30.0, gt=0, le=60)

    @field_validator("LOCAL_STT_SERVER_URL")
    @classmethod
    def validate_local_stt_server_url(cls, value: str) -> str:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"ws", "wss"} or not parsed.hostname:
            raise ValueError("LOCAL_STT_SERVER_URL must be a ws:// or wss:// URL with a host")
        if parsed.username or parsed.password or parsed.fragment:
            raise ValueError("LOCAL_STT_SERVER_URL cannot contain credentials or a fragment")
        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError("LOCAL_STT_SERVER_URL has an invalid port") from exc
        if port is not None and not 1 <= port <= 65535:
            raise ValueError("LOCAL_STT_SERVER_URL port must be between 1 and 65535")
        return value.strip().rstrip("/")

    @field_validator("OLLAMA_BASE_URL")
    @classmethod
    def validate_ollama_base_url(cls, value: str) -> str:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("OLLAMA_BASE_URL must be an http:// or https:// URL with a host")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("OLLAMA_BASE_URL cannot contain credentials, a query, or a fragment")
        return value.strip().rstrip("/")

    @field_validator("OLLAMA_MODEL")
    @classmethod
    def validate_ollama_model(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or len(normalized) > 200 or any(char.isspace() for char in normalized):
            raise ValueError("OLLAMA_MODEL must be a non-empty model tag without whitespace")
        return normalized

    @field_validator("LOCAL_STT_MODEL")
    @classmethod
    def validate_local_stt_model(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or len(normalized) > 200 or any(char.isspace() for char in normalized):
            raise ValueError("LOCAL_STT_MODEL must be a non-empty model name without whitespace")
        supported_sizes = {
            "tiny", "tiny.en", "base", "base.en", "small", "small.en", "medium", "medium.en",
            "large-v1", "large-v2", "large-v3", "large-v3-turbo", "large", "turbo",
            "distil-small.en", "distil-medium.en", "distil-large-v2", "distil-large-v3",
        }
        custom_model_ref = "/" in normalized and re.fullmatch(r"[/~A-Za-z0-9_.:-]+", normalized)
        if normalized not in supported_sizes and not custom_model_ref:
            raise ValueError("LOCAL_STT_MODEL must be a supported model size or a model path/repository")
        return normalized

    @field_validator("LOCAL_STT_LANGUAGE")
    @classmethod
    def validate_local_stt_language(cls, value: str | None) -> str | None:
        normalized = value.strip() if value else None
        if normalized and (len(normalized) > 35 or any(char.isspace() for char in normalized)):
            raise ValueError("LOCAL_STT_LANGUAGE must be a language code or None for auto-detection")
        if normalized and normalized.lower() == "auto":
            return None
        if normalized and not re.fullmatch(r"[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*", normalized):
            raise ValueError("LOCAL_STT_LANGUAGE must use a language tag such as en or en-US")
        return normalized

    DEEPGRAM_API_KEY: str = ""
    DEEPGRAM_MODEL: str = "nova-3"
    DEEPGRAM_SAMPLE_RATE: int = 16000
    DEEPGRAM_LANGUAGE: str = "en"
    DEEPGRAM_DIARIZATION_ENABLED: bool = False
    AUDIO_SAMPLE_RATE: int = 16000  # Default 16kHz linear PCM
    AUDIO_CHANNELS: int = 1         # Default mono
    AUDIO_BIT_DEPTH: int = 16       # 16-bit signed PCM
    AUDIO_CHUNK_DURATION_MS: int = 100
    AUDIO_BUFFER_MAX_SECONDS: float = 30.0
    AUDIO_MAX_CHUNK_BYTES: int = 1_048_576  # 1 MB max payload
    AUDIO_STORAGE_PATH: str = "/tmp/meetmind_audio"

    # ── Logging ───────────────────────────────────────────────────────────────
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT == "development"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


settings = get_settings()
