from datetime import datetime
from typing import Protocol


class PasswordHasherProtocol(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password: str, password_hash: str) -> bool: ...


class TokenGeneratorProtocol(Protocol):
    def generate(self) -> str: ...


class ApiKeyGeneratorProtocol(Protocol):
    def generate_api_key(self) -> str: ...


class ClockProtocol(Protocol):
    def now(self) -> datetime: ...
