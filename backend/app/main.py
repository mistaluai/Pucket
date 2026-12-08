from fastapi import FastAPI, Request, status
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


app = FastAPI(title="Prompt Service")
register_exception_handlers(app)
app.include_router(projects_router)
app.include_router(prompts_router)
app.include_router(prompt_version_router)
app.include_router(labels_router)
app.include_router(auth_router)
