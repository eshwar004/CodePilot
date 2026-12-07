"""A tiny synthetic token module for parser and retrieval examples."""


class TokenError(Exception):
    pass


def refresh_token(token: str, expires_at: int, now: int) -> str:
    """Refresh a token unless its expiry timestamp has passed."""
    if expires_at <= now:
        raise TokenError("expired token")
    return token
