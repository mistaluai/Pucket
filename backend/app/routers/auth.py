from fastapi import APIRouter, Depends, status

from app.core.dependencies import get_auth_service, get_current_user
from app.interfaces.services.auth_service import AuthServiceProtocol
from app.models.auth import UserRecord
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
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


@router.post("/login", status_code=status.HTTP_200_OK, response_model=TokenResponse)
async def login(
    body: LoginRequest,
    service: AuthServiceProtocol = Depends(get_auth_service),
) -> TokenResponse:
    return await service.login(
        email=body.email,
        password=body.password,
    )


@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: UserRecord = Depends(get_current_user),
) -> UserResponse:
    return UserResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        created_at=current_user.created_at,
    )
