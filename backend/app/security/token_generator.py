import hashlib
import secrets

from app.models.constants import API_KEY_PREFIX

TOKEN_PREFIX = "pck_"


def hash_token(token: str) -> str:
    """Return the lowercase hex SHA-256 digest of a high-entropy token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class TokenGenerator:
    """Cryptographically secure opaque bearer-token and API key generator."""

    def generate(self) -> str:
        while True:
            token = f"{TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
            if not token.startswith(API_KEY_PREFIX):
                return token

    def generate_api_key(self) -> str:
        return f"{API_KEY_PREFIX}{secrets.token_urlsafe(32)}"
