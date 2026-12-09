"""The ingress refuses a call without the operator token (OPS-01), before any service is reached."""

import pytest

from src.api.v1.operator_router import require_operator
from src.exceptions.app_exceptions import UnauthorizedError


@pytest.mark.req("OPS-01")
@pytest.mark.parametrize("authorization", ["", "Bearer wrong", "token", "Bearer token "])
async def test_a_missing_or_wrong_token_is_refused(authorization: str) -> None:
    with pytest.raises(UnauthorizedError):
        await require_operator(authorization=authorization, token="token")


async def test_the_operator_token_is_accepted() -> None:
    await require_operator(authorization="Bearer token", token="token")
