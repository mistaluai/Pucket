import secrets


class TokenGenerator:
    """Cryptographically secure opaque bearer-token generator."""

    def generate(self) -> str:
        return secrets.token_urlsafe(32)
