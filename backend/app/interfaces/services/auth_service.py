from typing import Protocol
from app.schemas.auth import UserResponse, TokenResponse


class AuthServiceProtocol(Protocol):
    async def register(
        self, email: str, password: str, full_name: str | None
    ) -> UserResponse: ...
    async def login(self, email: str, password: str) -> TokenResponse: ...
    async def get_me(self, token: str) -> UserResponse: ...
