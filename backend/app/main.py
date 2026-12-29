from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import logging
import math
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import Settings
from app.db.session import create_engine, session_factory_for_engine
from app.core.middleware import RequestBodySizeLimitMiddleware, RequestLoggingMiddleware
from app.routers.api_keys import router as api_keys_router
from app.routers.auth import router as auth_router
from app.routers.evaluations import router as evaluations_router
from app.routers.experiments import router as experiments_router
from app.routers.labels import router as labels_router
from app.routers.projects import router as projects_router
from app.routers.prompt_version import router as prompt_version_router
from app.routers.prompts import router as prompts_router
from app.services.errors import (
    BadRequestError,
    ConflictError,
    DomainError,
    ForbiddenError,
    GoneError,
    NotFoundError,
    UnauthorizedError,
)
import asyncio
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup and shutdown lifecycle."""
    logger.info("Starting %s", application.title)
    application.state.db_engine = create_engine(application.state.settings.database_url)
    application.state.db_session_factory = session_factory_for_engine(
        application.state.db_engine
    )
    application.state.started = True
    try:
        yield
    finally:
        application.state.started = False
        await application.state.db_engine.dispose()
        logger.info("Shutting down %s", application.title)


def configure_cors(application: FastAPI, settings: Settings | None = None) -> None:
    """Register CORS middleware using configured allowed origins."""
    cors_origins = (settings or Settings()).cors_origins
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials="*" not in cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Idempotent-Replay"],
    )


def _sanitize_non_finite_floats(value: Any) -> Any:
    """Replace NaN/Infinity floats so 422 JSON responses remain RFC 8259 compliant."""
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, dict):
        return {k: _sanitize_non_finite_floats(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_non_finite_floats(item) for item in value]
    return value


def register_exception_handlers(application: FastAPI) -> None:
    """Register global handlers mapping domain and unexpected errors to HTTP responses."""

    async def _validation_handler(_request: Request, exc: Exception) -> JSONResponse:
        errors = exc.errors() if isinstance(exc, RequestValidationError) else []
        sanitized = _sanitize_non_finite_floats(jsonable_encoder(errors))
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": sanitized, "code": "VALIDATION_ERROR"},
        )

    application.add_exception_handler(RequestValidationError, _validation_handler)
    error_status_map = (
        (BadRequestError, status.HTTP_400_BAD_REQUEST),
        (NotFoundError, status.HTTP_404_NOT_FOUND),
        (ConflictError, status.HTTP_409_CONFLICT),
        (GoneError, status.HTTP_410_GONE),
        (UnauthorizedError, status.HTTP_401_UNAUTHORIZED),
        (ForbiddenError, status.HTTP_403_FORBIDDEN),
    )

    for exc_class, status_code in error_status_map:

        async def _handler(
            request: Request, exc: Exception, code: int = status_code
        ) -> JSONResponse:
            if code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
                logger.warning(
                    "Access denied (%s) on %s %s: %s",
                    code,
                    request.method,
                    request.url.path,
                    exc,
                )
            error_code = exc.code if isinstance(exc, DomainError) else "DOMAIN_ERROR"
            return JSONResponse(
                status_code=code,
                content={"detail": str(exc), "code": error_code},
            )

        application.add_exception_handler(exc_class, _handler)

    async def _unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.exception(
            "Unhandled error on %s %s",
            request.method,
            request.url.path,
            exc_info=exc,
            extra={"request_id": request_id},
        )
        headers = {"X-Request-ID": request_id} if request_id else None
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error", "code": "INTERNAL_ERROR"},
            headers=headers,
        )

    application.add_exception_handler(Exception, _unhandled_exception_handler)


def register_routes(application: FastAPI) -> None:
    """Register service endpoints and domain routers."""

    @application.get("/health", status_code=status.HTTP_200_OK, tags=["health"])
    async def health_check() -> JSONResponse:
        """Liveness probe: confirm the API process has started."""
        if getattr(application.state, "started", False):
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={"status": "ok"},
            )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unavailable"},
        )

    @application.get("/health/ready", status_code=status.HTTP_200_OK, tags=["health"])
    async def readiness_check() -> JSONResponse:
        """Readiness probe: return alive only when API and database are healthy."""
        api_healthy = bool(getattr(application.state, "started", False))
        database_healthy = False

        async def _ping_database(engine: Any) -> None:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))

        if api_healthy:
            engine = getattr(application.state, "db_engine", None)
            if engine is not None:
                try:
                    await asyncio.wait_for(_ping_database(engine), timeout=2.0)
                    database_healthy = True
                except Exception:
                    logger.exception("Database readiness check failed")

        if api_healthy and database_healthy:
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={"status": "alive", "api": "ok", "database": "ok"},
            )

        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "unavailable",
                "api": "ok" if api_healthy else "unavailable",
                "database": "ok" if database_healthy else "unavailable",
            },
        )

    application.include_router(projects_router)
    application.include_router(api_keys_router)
    application.include_router(prompts_router)
    application.include_router(prompt_version_router)
    application.include_router(labels_router)
    application.include_router(evaluations_router)
    application.include_router(experiments_router)
    application.include_router(auth_router)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    resolved_settings = settings or Settings()
    configure_logging(resolved_settings.log_level)
    application = FastAPI(
        title=resolved_settings.app_name,
        debug=resolved_settings.debug,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.add_middleware(
        RequestBodySizeLimitMiddleware,
        max_body_bytes=resolved_settings.max_request_body_bytes,
    )
    application.add_middleware(RequestLoggingMiddleware)
    configure_cors(application, resolved_settings)
    register_exception_handlers(application)
    register_routes(application)
    return application


app = create_app()
