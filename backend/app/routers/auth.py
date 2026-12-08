from fastapi import APIRouter, Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from interfaces.services.auth import AuthServiceProtocol
from schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from services.errors import UnauthorizedError
from services.mock.auth_mock import AuthService

auth_router = APIRouter(prefix="/auth", tags=["auth"])
bearer_scheme = HTTPBearer(auto_error=False)


def get_auth_service() -> AuthServiceProtocol:
    return AuthService()


@auth_router.post(
    "/register", status_code=status.HTTP_201_CREATED, response_model=UserResponse
)
async def register(
    body: RegisterRequest,
    service: AuthServiceProtocol = Depends(get_auth_service),
) -> UserResponse:
    return await service.register(
        email=body.email,
        password=body.password,
        full_name=body.full_name,
    )


@auth_router.post(
    "/login", status_code=status.HTTP_200_OK, response_model=TokenResponse
)
async def login(
    body: LoginRequest,
    service: AuthServiceProtocol = Depends(get_auth_service),
) -> TokenResponse:
    return await service.login(
        email=body.email,
        password=body.password,
    )


@auth_router.get("/me", response_model=UserResponse)
async def get_me(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    service: AuthServiceProtocol = Depends(get_auth_service),
) -> UserResponse:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Missing or invalid authorization header")
    return await service.get_me(token=credentials.credentials)
