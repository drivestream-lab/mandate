"""When an installation token is replaced, and what an App's signed assertion claims (pure)."""

from datetime import datetime, timedelta

TOKEN_REFRESH_MARGIN = timedelta(minutes=5)
"""A cached token with less than this left is replaced before use."""
ASSERTION_BACKDATE_SECONDS = 60
"""GitHub allows for clock drift; the assertion is backdated by this much."""
ASSERTION_LIFETIME_SECONDS = 540
"""Under GitHub's ten-minute limit."""


def token_is_fresh(now: datetime, expires_at: datetime) -> bool:
    """A cached token is used only until five minutes before it expires, by the wall clock, so a
    worker whose host slept past the expiry asks for a new one."""
    return now < expires_at - TOKEN_REFRESH_MARGIN


def assertion_claims(app_id: str, now_epoch: int) -> dict[str, int | str]:
    """The claims of the App's RS256 assertion used to mint an installation token."""
    return {
        "iat": now_epoch - ASSERTION_BACKDATE_SECONDS,
        "exp": now_epoch + ASSERTION_LIFETIME_SECONDS,
        "iss": app_id,
    }
