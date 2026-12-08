"""Fixtures for signing a gate on real sandbox pull requests.

Three real identities take part. Mandate's own App (the test App) reads pull requests and
posts mandate/gate-decision. The author, mandate-builder, opens the pull requests. The signer,
mandate-challenger, holds the sandbox gates at L0 and signs. The author and signer tokens come
from the environment (MANDATE_JOURNEY_AUTHOR_TOKEN, MANDATE_JOURNEY_SIGNER_TOKEN); a missing
token fails the run at once. Pull requests and branches are removed at the end.
"""

import base64
import os
import time
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
import pytest_asyncio
from pydantic import BaseModel, ConfigDict

from src.configs.github_app_settings import GitHubAppSettings
from src.infra_services.github_app_service import GitHubAppService
from src.models.gate_models import PullRequestRef
from tests.journeys.decide_blind_first.test_call_sealed_before_the_holder_sees_the_decision import (
    app_postgres,
    throwaway_database,
)
from tests.journeys.journey_support import (
    SANDBOX_REPOS,
    AppCredentials,
    SandboxGitHub,
)
from tests.journeys.test_agents.conftest import agent_host, desk
from tests.contract.paperclip.conftest import mandate_identity, paperclip
from tests.contract.paperclip.paperclip_stack import MandateIdentity

__all__ = [
    "agent_host",
    "app_postgres",
    "desk",
    "mandate_identity",
    "paperclip",
    "throwaway_database",
]

OWNER = "drivestream-lab"
REPO = SANDBOX_REPOS[1]
"""How long to wait for GitHub to show a pushed head on the pull request."""
"""How long to wait for a posted status to be readable back."""


STATUS_VISIBLE_SECONDS = 20
"""How long to wait for a posted status to be readable back."""


class _Created(BaseModel):
    model_config = ConfigDict(extra="ignore")
    number: int
    node_id: str


class _Head(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sha: str


class _PullHead(BaseModel):
    model_config = ConfigDict(extra="ignore")
    head: _Head
    node_id: str


class _Status(BaseModel):
    model_config = ConfigDict(extra="ignore")
    context: str
    state: str
    description: str | None = None


class _Combined(BaseModel):
    model_config = ConfigDict(extra="ignore")
    statuses: list[_Status]


def _token_from_environment(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        pytest.fail(
            f"{name} is not set: run the journey under the swarm role that supplies it "
            "(see tests/journeys/README.md)",
            pytrace=False,
        )
    return value


def _client(token: str) -> httpx.Client:
    return httpx.Client(
        base_url=f"https://api.github.com/repos/{OWNER}/{REPO}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=30,
    )


class SandboxPullRequest:
    """One draft pull request authored by mandate-builder, signed or not by mandate-challenger."""

    def __init__(
        self, ref: PullRequestRef, branch: str, author: str, signer: str, mandate: str
    ) -> None:
        self.ref = ref
        self._author = author
        self._signer = signer
        self._mandate = mandate
        self._extra: list[int] = []

    def head_sha(self) -> str:
        with _client(self._mandate) as client:
            reply = client.get(f"/pulls/{self.ref.number}").raise_for_status()
        return _PullHead.model_validate_json(reply.content).head.sha

    def add_label(self, token: str, label: str) -> None:
        with _client(token) as client:
            client.post(
                f"/issues/{self.ref.number}/labels", json={"labels": [label]}
            ).raise_for_status()

    def review(self, token: str, event: str, body: str) -> None:
        with _client(token) as client:
            client.post(
                f"/pulls/{self.ref.number}/reviews",
                json={"commit_id": self.head_sha(), "event": event, "body": body},
            ).raise_for_status()

    def gate_decision(self, expected: str | None = None) -> _Status | None:
        """The mandate/gate-decision status on the current head, read back from GitHub. With an
        expected state it polls until that state shows (a status written a moment ago can still
        read as the older one), and returns whatever it last read when the time is up."""
        deadline = time.monotonic() + STATUS_VISIBLE_SECONDS
        while True:
            with _client(self._mandate) as client:
                reply = client.get(f"/commits/{self.head_sha()}/status").raise_for_status()
            found = [s for s in _Combined.model_validate_json(reply.content).statuses
                     if s.context == "mandate/gate-decision"]  # fmt: skip
            current = found[0] if found else None
            matches = current is not None and (expected is None or current.state == expected)
            if matches or time.monotonic() >= deadline:
                return current
            time.sleep(1)

    def close(self) -> None:
        with _client(self._author) as client:
            for number in (self.ref.number, *self._extra):
                client.patch(f"/pulls/{number}", json={"state": "closed"})


class SandboxDesk:
    """Opens draft pull requests as the author and closes them at the end."""

    def __init__(self, sandbox: SandboxGitHub, author: str, signer: str, mandate: str) -> None:
        self._sandbox = sandbox
        self._author = author
        self._signer = signer
        self._mandate = mandate
        self._opened: list[SandboxPullRequest] = []

    def open_pull_request(self, name: str) -> SandboxPullRequest:
        branch = self._sandbox.create_branch(REPO, name)
        with _client(self._author) as client:
            client.put(
                f"/contents/{name}.txt",
                json={
                    "message": f"journey file {name}",
                    "content": base64.b64encode(name.encode()).decode(),
                    "branch": branch,
                },
            ).raise_for_status()
            created = _Created.model_validate_json(
                client.post(
                    "/pulls",
                    json={
                        "title": f"[journey] {name}",
                        "head": branch,
                        "base": "develop",
                        "draft": True,
                    },
                )
                .raise_for_status()
                .content
            )
        pull = SandboxPullRequest(
            PullRequestRef(repo=REPO, number=created.number),
            branch,
            self._author,
            self._signer,
            self._mandate,
        )
        self._opened.append(pull)
        return pull

    def close_all(self) -> None:
        for pull in self._opened:
            pull.close()


@pytest.fixture
def signer_token() -> str:
    return _token_from_environment("MANDATE_JOURNEY_SIGNER_TOKEN")


@pytest.fixture
def author_token() -> str:
    return _token_from_environment("MANDATE_JOURNEY_AUTHOR_TOKEN")


@pytest.fixture
def mandate_token(test_app_credentials: AppCredentials) -> str:
    return test_app_credentials.installation_token(SANDBOX_REPOS)


@pytest.fixture
def sandbox_desk(
    sandbox_github: SandboxGitHub, author_token: str, signer_token: str, mandate_token: str
) -> Iterator[SandboxDesk]:
    opened = SandboxDesk(sandbox_github, author_token, signer_token, mandate_token)
    try:
        yield opened
    finally:
        opened.close_all()


@pytest_asyncio.fixture
async def github_app(test_app_credentials: AppCredentials) -> AsyncIterator[GitHubAppService]:
    """Mandate's GitHub client, built from the test App's credential files."""
    folder = test_app_credentials.private_key_path.parent
    service = GitHubAppService(
        GitHubAppSettings(
            app_id_file=folder / "github-app-id",
            installation_id_file=folder / "github-app-installation-id",
            private_key_file=test_app_credentials.private_key_path,
        )
    )
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


class BoardUser:
    """The test stack's Paperclip board user, who answers questions as a person."""

    def __init__(self, identity: MandateIdentity) -> None:
        self.user_id = identity.board_user_id
        self._http = httpx.Client(
            base_url=identity.base_url, headers={"Origin": identity.base_url}, timeout=60
        )
        self._http.post(
            "/api/auth/sign-in/email",
            json={"email": identity.board_email, "password": identity.board_password},
        ).raise_for_status()

    def answer(self, issue_id: str, question_id: str, answer_id: str, option_id: str) -> None:
        self._http.post(
            f"/api/issues/{issue_id}/interactions/{question_id}/respond",
            json={"answers": [{"questionId": answer_id, "optionIds": [option_id]}]},
        ).raise_for_status()

    def close(self) -> None:
        self._http.close()


@pytest.fixture
def board_user(mandate_identity: MandateIdentity) -> Iterator[BoardUser]:
    user = BoardUser(mandate_identity)
    try:
        yield user
    finally:
        user.close()
