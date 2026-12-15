import secrets


class TokenGenerator:
    """Cryptographically secure bearer-token generator."""

    def generate(self) -> str:
        return f"mock-token-{secrets.token_urlsafe(32)}"
