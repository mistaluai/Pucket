import secrets

TOKEN_PREFIX = "pck_"


class TokenGenerator:
    """Cryptographically secure opaque bearer-token generator."""

    def generate(self) -> str:
        return f"{TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
