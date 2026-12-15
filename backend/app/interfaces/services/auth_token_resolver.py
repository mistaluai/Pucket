from typing import Protocol

from schemas.auth import UserRecord


class AuthTokenResolverProtocol(Protocol):
    async def resolve_token(self, token: str) -> UserRecord: ...
