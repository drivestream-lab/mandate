"""A long-lived worker never trusts an installation token past five minutes before its expiry,
by the wall clock, so a host that slept is covered. GitHub's answer always names the expiry; one
without it is refused (ER-09), never given a guessed lifetime. Tested as pure rules: an expiry
cannot be produced on demand against the live GitHub."""

import pytest

from src.infra_services.github_app_service import token_is_fresh

pytestmark = pytest.mark.req("REQ-23")

_EXPIRES = 10_000.0


def test_a_token_is_used_until_five_minutes_before_it_expires() -> None:
    assert token_is_fresh(_EXPIRES - 3600, _EXPIRES)
    assert token_is_fresh(_EXPIRES - 5 * 60 - 1, _EXPIRES)


def test_a_token_inside_the_margin_or_past_its_expiry_is_replaced() -> None:
    assert not token_is_fresh(_EXPIRES - 4 * 60, _EXPIRES)
    assert not token_is_fresh(_EXPIRES + 1, _EXPIRES)
    assert not token_is_fresh(0.0, 0.0)  # no token yet
