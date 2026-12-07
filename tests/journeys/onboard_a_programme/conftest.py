"""Fixtures for onboarding a programme: the sandbox meta repo, real GitHub access, hired agents.

The programme configuration is committed to a branch of mandate-sandbox-meta under this run's
namespace (the session cleanup deletes it), and the services read it back at that commit.
"""

import base64
from uuid import uuid4
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest

from src.business_services.programmes.programme_from_meta_service import ProgrammeFromMetaService
from src.business_services.programmes.programme_readiness_service import ProgrammeReadinessService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from tests.contract.paperclip.conftest import mandate_identity, paperclip
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.journey_support import (
    SANDBOX_REPOS,
    AppCredentials,
    RunNamespace,
    SandboxGitHub,
    at_sandbox_pin,
    repository_access_as_the_test_app,
    sandbox_pin,
)

__all__ = ["mandate_identity", "paperclip"]

META_REPO = "mandate-sandbox-meta"
_OWNER = "drivestream-lab"
_FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "onboard_a_programme"
_ROLE_AGENTS = ("sandbox-coder", "sandbox-design-decider")


def _commit_on_run_branch(
    credentials: AppCredentials, namespace: RunNamespace, name: str, path: str, content: bytes
) -> str:
    """Branch develop under this run's namespace, replace one file, return the new commit sha."""
    token = credentials.installation_token(SANDBOX_REPOS)
    with httpx.Client(
        base_url=f"https://api.github.com/repos/{_OWNER}/{META_REPO}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    ) as client:
        base = client.get("/git/ref/heads/develop").raise_for_status().json()["object"]["sha"]
        # Unique per call: two journey folders that import this session fixture each build it,
        # and both branches live under the run's namespace, so its teardown deletes both.
        branch = namespace.branch(f"{name}-{uuid4().hex[:8]}")
        client.post(
            "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base}
        ).raise_for_status()
        current = client.get(f"/contents/{path}", params={"ref": base}).raise_for_status().json()
        put = client.put(
            f"/contents/{path}",
            json={
                "message": f"{namespace.prefix} {name}",
                "content": base64.b64encode(content).decode(),
                "branch": branch,
                "sha": current["sha"],
            },
        ).raise_for_status()
        return str(put.json()["commit"]["sha"])


@pytest.fixture(scope="session")
def pinned_release(test_app_credentials: AppCredentials) -> tuple[str, str, str]:
    """The skills release the sandbox meta repo pins now: repo, ref and commit."""
    return sandbox_pin(test_app_credentials.installation_token(SANDBOX_REPOS))


@pytest.fixture(scope="session")
def meta_commit(
    test_app_credentials: AppCredentials,
    run_namespace: RunNamespace,
    sandbox_github: SandboxGitHub,
) -> str:
    """A commit on a run branch of the meta repo that holds the fixture programme.yaml.

    Depending on sandbox_github means its teardown deletes the branch.
    """
    content = at_sandbox_pin(
        (_FIXTURE / "sandbox_meta_config" / "programme.yaml").read_bytes(),
        test_app_credentials.installation_token(SANDBOX_REPOS),
    )
    return _commit_on_run_branch(
        test_app_credentials, run_namespace, "programme-config", "config/programme.yaml", content
    )


@pytest.fixture(scope="session")
def meta_commit_pinning_a_missing_tag(
    test_app_credentials: AppCredentials,
    run_namespace: RunNamespace,
    sandbox_github: SandboxGitHub,
) -> str:
    """A meta repo commit whose harness pin names a skills release that does not exist."""
    token = test_app_credentials.installation_token(SANDBOX_REPOS)
    pin = httpx.get(
        f"https://api.github.com/repos/{_OWNER}/{META_REPO}/contents/.harness-pin.yaml",
        params={"ref": "develop"},
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json"},
        timeout=30,
    ).raise_for_status()
    pinned = sandbox_pin(token)[1]
    changed = pin.text.replace(f"ref: {pinned}", "ref: v9.9.9")
    assert changed != pin.text
    return _commit_on_run_branch(
        test_app_credentials, run_namespace, "missing-tag", ".harness-pin.yaml", changed.encode()
    )


@pytest.fixture(scope="session")
def role_agents(mandate_identity: MandateIdentity) -> Iterator[tuple[str, ...]]:
    """The agents filling the fixture's roles, hired in this run's Paperclip by the board."""
    with httpx.Client(
        base_url=mandate_identity.base_url,
        headers={"Origin": mandate_identity.base_url},
        timeout=60,
    ) as board:
        board.post(
            "/api/auth/sign-in/email",
            json={
                "email": mandate_identity.board_email,
                "password": mandate_identity.board_password,
            },
        ).raise_for_status()
        for name in _ROLE_AGENTS:
            board.post(
                f"/api/companies/{mandate_identity.company_id}/agents",
                json={
                    "name": name,
                    "role": "engineer",
                    "title": name,
                    "adapterType": "process",
                    "adapterConfig": {"command": "true"},
                },
            ).raise_for_status()
    yield _ROLE_AGENTS


@pytest.fixture
async def repository_access(
    test_app_credentials: AppCredentials,
) -> AsyncIterator[GitHubRepositoryAccessService]:
    async with repository_access_as_the_test_app(test_app_credentials) as access:
        yield access


@pytest.fixture
def programme_from_meta(
    paperclip: PaperclipService, repository_access: GitHubRepositoryAccessService
) -> ProgrammeFromMetaService:
    return ProgrammeFromMetaService(paperclip, repository_access)


@pytest.fixture
def readiness(
    paperclip: PaperclipService, repository_access: GitHubRepositoryAccessService
) -> ProgrammeReadinessService:
    return ProgrammeReadinessService(paperclip, repository_access)
