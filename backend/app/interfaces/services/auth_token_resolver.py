from typing import Protocol

from app.schemas.auth import UserRecord


class AuthTokenResolverProtocol(Protocol):
    async def resolve_token(self, token: str) -> UserRecord: ...
