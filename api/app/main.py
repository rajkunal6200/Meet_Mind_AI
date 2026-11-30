"""
MeetMind AI — FastAPI application factory.
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, ORJSONResponse

from app.api.v1.router import api_router
from app.api.ws.audio_ws import ws_router
from app.audio.exceptions import (
    AudioBufferOverflowError,
    AudioError,
    MalformedAudioError,
    UnsupportedAudioFormatError,
)
from app.audio.manager import get_audio_stream_manager
from app.websockets.endpoints import websocket_router
from app.websockets.manager import get_websocket_manager
from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.db.redis import close_redis_pool
from app.integrations.exceptions import (
    IntegrationError,
    InvalidOAuthStateError,
    MeetingConnectionError,
    MeetingNotFoundError,
    OAuthError,
    ProviderNotFoundError,
    UnsupportedOperationError,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup and shutdown lifecycle."""
    configure_logging()
    logger = get_logger(__name__)
    logger.info(
        "Starting MeetMind AI API",
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
    )

    yield  # ── Application running ──────────────────────────────────────────

    logger.info("Shutting down MeetMind AI API")
    await get_audio_stream_manager().stop_all()
    await get_websocket_manager().close_all()
    await close_redis_pool()


def create_application() -> FastAPI:
    """Application factory — builds and configures the FastAPI instance."""
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "MeetMind AI API — real-time meeting transcription, speaker identification, "
            "AI-powered summaries, and action-item extraction."
        ),
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
        openapi_url="/openapi.json" if settings.is_development else None,
        default_response_class=ORJSONResponse,
        lifespan=lifespan,
    )

    # ── Middleware ────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # ── Exception Handlers ───────────────────────────────────────────────────
    @app.exception_handler(ProviderNotFoundError)
    async def provider_not_found_handler(request: Request, exc: ProviderNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": exc.message, "provider": exc.provider})

    @app.exception_handler(InvalidOAuthStateError)
    async def invalid_oauth_state_handler(request: Request, exc: InvalidOAuthStateError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": exc.message, "provider": exc.provider})

    @app.exception_handler(OAuthError)
    async def oauth_error_handler(request: Request, exc: OAuthError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": exc.message, "provider": exc.provider})

    @app.exception_handler(MeetingNotFoundError)
    async def meeting_not_found_handler(request: Request, exc: MeetingNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": exc.message})

    @app.exception_handler(MeetingConnectionError)
    async def meeting_connection_error_handler(request: Request, exc: MeetingConnectionError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_502_BAD_GATEWAY, content={"detail": exc.message, "provider": exc.provider})

    @app.exception_handler(UnsupportedOperationError)
    async def unsupported_op_handler(request: Request, exc: UnsupportedOperationError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": exc.message})

    @app.exception_handler(MalformedAudioError)
    async def malformed_audio_handler(request: Request, exc: MalformedAudioError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": exc.message})

    @app.exception_handler(UnsupportedAudioFormatError)
    async def unsupported_format_handler(request: Request, exc: UnsupportedAudioFormatError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, content={"detail": exc.message})

    @app.exception_handler(AudioBufferOverflowError)
    async def buffer_overflow_handler(request: Request, exc: AudioBufferOverflowError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_429_TOO_MANY_REQUESTS, content={"detail": exc.message})

    # ── Routers ───────────────────────────────────────────────────────────────
    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    app.include_router(ws_router)
    app.include_router(websocket_router)

    return app


app = create_application()
