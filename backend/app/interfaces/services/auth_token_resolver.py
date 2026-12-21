from typing import Protocol

from app.models.auth import UserRecord


class AuthTokenResolverProtocol(Protocol):
    async def resolve_token(self, token: str) -> UserRecord: ...
