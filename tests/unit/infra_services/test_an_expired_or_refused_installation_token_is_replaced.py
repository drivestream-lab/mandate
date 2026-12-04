# pyright: reportPrivateUsage=false
"""A long-lived worker never trusts a token past its expiry (wall clock, so a host that slept is
covered), and a 401 gets one new token and one more try."""

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from src.configs.github_app_settings import GitHubAppSettings
from src.infra_services.github_app_service import GitHubAppService, GitHubError

pytestmark = pytest.mark.req("REQ-23")


def _service(tmp_path: Path, handler: object) -> GitHubAppService:
    for name, text in (("app", "1"), ("inst", "2"), ("key", "pem")):
        (tmp_path / name).write_text(text)
    settings = GitHubAppSettings(
        app_id_file=tmp_path / "app", installation_id_file=tmp_path / "inst",
        private_key_file=tmp_path / "key",
    )  # fmt: skip
    service = GitHubAppService(settings)
    service._app_jwt = lambda: "jwt"  # type: ignore[method-assign]
    service._client = httpx.AsyncClient(
        base_url="https://api.test", transport=httpx.MockTransport(handler)  # type: ignore[arg-type]
    )
    return service


class _Github:
    """Issues numbered tokens; a call is accepted only with the latest one."""

    def __init__(self, expires_in: timedelta = timedelta(hours=1)) -> None:
        self.minted = 0
        self.expires_in = expires_in
        self.revoked_through = 0
        self.seen: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/access_tokens"):
            self.minted += 1
            when = (datetime.now(UTC) + self.expires_in).isoformat()
            return httpx.Response(201, json={"token": f"t{self.minted}", "expires_at": when})
        token = request.headers["authorization"].split()[-1]
        self.seen.append(token)
        if int(token[1:]) <= self.revoked_through:
            return httpx.Response(401, json={"message": "Bad credentials"})
        return httpx.Response(200, json={"ok": True})


async def test_a_token_is_reused_until_five_minutes_before_it_expires(tmp_path: Path) -> None:
    github = _Github()
    service = _service(tmp_path, github)
    assert await service._token_for_calls() == await service._token_for_calls() == "t1"
    assert github.minted == 1
    service._token_expires_at = time.time() + 4 * 60  # under the margin
    assert await service._token_for_calls() == "t2"


async def test_an_expired_token_is_replaced_before_the_call_is_made(tmp_path: Path) -> None:
    github = _Github()
    service = _service(tmp_path, github)
    await service._token_for_calls()
    service._token_expires_at = time.time() - 1  # the worker slept past the expiry
    response = await service._send("GET", "/repos/o/r", None, None, True)
    assert response.status_code == 200 and github.seen == ["t2"]


async def test_a_401_gets_one_new_token_and_one_more_try(tmp_path: Path) -> None:
    github = _Github()
    service = _service(tmp_path, github)
    await service._token_for_calls()
    github.revoked_through = 1  # GitHub no longer honours t1 although we think it is fine
    response = await service._send("POST", "/repos/o/r/x", None, {"a": 1}, False)
    assert response.status_code == 200
    assert github.seen == ["t1", "t2"] and github.minted == 2


async def test_a_401_that_persists_is_refused_after_that_one_retry(tmp_path: Path) -> None:
    github = _Github()
    github.revoked_through = 99
    service = _service(tmp_path, github)
    with pytest.raises(GitHubError, match="401"):
        await service._get("/repos/o/r")
    assert github.minted == 2 and len(github.seen) == 2
