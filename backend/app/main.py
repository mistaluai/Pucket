from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from routers.auth import router as auth_router
from routers.labels import router as labels_router
from routers.projects import router as projects_router
from routers.prompt_version import router as prompt_version_router
from routers.prompts import router as prompts_router
from services.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)

logger = logging.getLogger(__name__)


def _get_cors_origins() -> list[str]:
    """Parse allowed CORS origins from CORS_ORIGINS, defaulting to wildcard."""
    raw_origins = os.getenv("CORS_ORIGINS", "*")
    origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
    return origins or ["*"]


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown lifecycle."""
    logger.info("Starting %s", application.title)
    application.state.started = True
    try:
        yield
    finally:
        application.state.started = False
        logger.info("Shutting down %s", application.title)


def configure_cors(application: FastAPI) -> None:
    """Register CORS middleware using configured allowed origins."""
    cors_origins = _get_cors_origins()
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials="*" not in cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )


def register_exception_handlers(application: FastAPI) -> None:
    """Register global handlers mapping domain errors to HTTP status codes."""
    error_status_map = (
        (NotFoundError, status.HTTP_404_NOT_FOUND),
        (ConflictError, status.HTTP_409_CONFLICT),
        (UnauthorizedError, status.HTTP_401_UNAUTHORIZED),
        (ForbiddenError, status.HTTP_403_FORBIDDEN),
    )

    for exc_class, status_code in error_status_map:

        async def _handler(
            _request: Request, exc: Exception, code: int = status_code
        ) -> JSONResponse:
            return JSONResponse(status_code=code, content={"detail": str(exc)})

        application.add_exception_handler(exc_class, _handler)


def register_routes(application: FastAPI) -> None:
    """Register service endpoints and domain routers."""

    @application.get("/health", status_code=status.HTTP_200_OK, tags=["health"])
    async def health_check() -> dict[str, str]:
        """Return service health status."""
        return {"status": "ok"}

    application.include_router(projects_router)
    application.include_router(prompts_router)
    application.include_router(prompt_version_router)
    application.include_router(labels_router)
    application.include_router(auth_router)


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    application = FastAPI(title="Prompt Service", lifespan=lifespan)
    configure_cors(application)
    register_exception_handlers(application)
    register_routes(application)
    return application


app = create_app()
