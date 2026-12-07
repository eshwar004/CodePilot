"""Synthetic route that demonstrates a caller dependency."""

from app.auth.token import refresh_token


def renew_session(token: str, expires_at: int, now: int) -> str:
    return refresh_token(token, expires_at, now)
