"""Journey: the forge publishes a work item's files and opens its pull request on the sandbox.

Real GitHub, in the run's namespace on mandate-sandbox-meta, acting as the selected test App (run it
as test-2: the forge is a pool App, never Mandate's own signer App). It proves: a commit with a
delete and a trailer is made once and a replay returns the same commit; only allowlisted paths are
published and a REVIEWERS or workflow file is refused; the pull request opens ready into develop with
`prd/revised`, and a second open reuses it; the forge refuses to start as the signer.
"""

import json
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from src.business_services.lane.forge_service import ForgeService
from src.configs.github_app_settings import GitHubAppSettings
from src.engine.lane.lane_rules import LaneRefusedError, parse_handoff
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.infra_services.github_forge_service import ForgeIdentityError, GitHubForgeService
from src.models.contract_models import PinnedContract
from src.models.lane_models import Handoff
from tests.journeys.journey_support import (
    AppCredentials,
    RunNamespace,
    SandboxGitHub,
    signer_secrets_folder,
)

pytestmark = pytest.mark.req("REQ-23")

_REPO = "mandate-sandbox-meta"
_FIXTURES = Path(__file__).parents[2] / "fixtures" / "lane-rc7"
_PIN = PinnedContract(
    repo="prayog-skills",
    ref="v3.0.0-rc.7",
    commit="7a1dd092ed75bf2535e961219ac2644601017855",
    contract=parse_contract((_FIXTURES / "delivery-contract.yaml").read_text()),
    workflow=parse_workflow((_FIXTURES / "workflow.yaml").read_text()),
)
_SIGNER_FOLDER = signer_secrets_folder(Path.home())


def _settings(credentials: AppCredentials) -> GitHubAppSettings:
    folder = credentials.private_key_path.parent
    return GitHubAppSettings(
        app_id_file=folder / "github-app-id",
        installation_id_file=folder / "github-app-installation-id",
        private_key_file=credentials.private_key_path,
    )


def _signer_settings() -> GitHubAppSettings:
    keys = sorted(_SIGNER_FOLDER.glob("*.pem"))
    return GitHubAppSettings(
        app_id_file=_SIGNER_FOLDER / "github-app-id",
        installation_id_file=_SIGNER_FOLDER / "github-app-installation-id",
        private_key_file=keys[0],
    )


def _handoff(stage: str, outcome: str, includable: list[str], extra: str = "") -> Handoff:
    forge = json.dumps({"includable": includable})
    text = (
        f"handoff:\n  contract: sdd-delivery/v3\n  stage: {stage}\n  outcome: {outcome}\n"
        f"  artifact: {{path: null}}\n  blockers: []\n  signals: {{}}\n  next_candidates: []\n"
        f"  human_checkpoint: false\n  external_action: false\n  forge: {forge}\n{extra}"
    )
    parsed = parse_handoff(text)
    assert isinstance(parsed, Handoff), parsed
    return parsed


@pytest_asyncio.fixture
async def forge(test_app_credentials: AppCredentials) -> AsyncIterator[GitHubForgeService]:
    if test_app_credentials.app_id == _signer_app_id():
        pytest.fail("run the forge journey as a pool App (MANDATE_JOURNEY_TEST_APP=test-2)")
    service = GitHubForgeService(_settings(test_app_credentials), _signer_settings())
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


def _signer_app_id() -> str:
    return (_SIGNER_FOLDER / "github-app-id").read_text(encoding="utf-8").strip()


async def test_the_forge_refuses_to_start_as_the_signer(
    test_app_credentials: AppCredentials,
) -> None:
    service = GitHubForgeService(_settings(test_app_credentials), _settings(test_app_credentials))
    with pytest.raises(ForgeIdentityError):
        await service.initialize()


async def test_a_hop_is_committed_once_with_deletes_and_only_allowed_paths(
    forge: GitHubForgeService,
    sandbox_github: SandboxGitHub,
    run_namespace: RunNamespace,
    test_app_credentials: AppCredentials,
) -> None:
    service = ForgeService(forge)
    branch = run_namespace.branch("forge-a")
    item = f"wi-{run_namespace.run_id}"
    outline = "# Outline\n\nA brief.\n"

    first = await service.commit_workspace(
        _PIN, _REPO, branch, "develop", item, "forge-ab", "write-outline", 1,
        _handoff("write-outline", "pass", ["docs/outline/forge-ab.md"]),
        {"docs/outline/forge-ab.md": outline},
    )  # fmt: skip
    assert first is not None and first.created
    replay = await service.commit_workspace(
        _PIN, _REPO, branch, "develop", item, "forge-ab", "write-outline", 1,
        _handoff("write-outline", "pass", ["docs/outline/forge-ab.md"]),
        {"docs/outline/forge-ab.md": outline},
    )  # fmt: skip
    assert replay is not None and replay.sha == first.sha and not replay.created

    prd = "# PRD\n\nOne.\n"
    second = await service.commit_workspace(
        _PIN, _REPO, branch, "develop", item, "forge-ab", "write-prd", 1,
        _handoff("write-prd", "pass", ["docs/prd/forge-ab/1.md"]),
        {"docs/prd/forge-ab/1.md": prd},
        drops=("write-prd",), also=("prd-candidate",),
    )  # fmt: skip
    assert second is not None and second.created and second.sha != first.sha
    files = await forge.read_tree_files(_REPO, branch)
    assert "docs/prd/forge-ab/1.md" in files and "docs/outline/forge-ab.md" not in files

    token = test_app_credentials.installation_token((_REPO,))
    with httpx.Client(
        base_url="https://api.github.com/repos/drivestream-lab",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        commit = client.get(f"/{_REPO}/commits/{second.sha}").raise_for_status().json()
    assert f"Mandate-Work-Item: {item}" in commit["commit"]["message"]
    assert "Mandate-Visit: 1" in commit["commit"]["message"]
    assert commit["author"]["login"] == (await forge.app_login())
    assert commit["author"]["login"] != _signer_login()

    for bad in ("REVIEWERS", ".github/workflows/x.yml", "CODEOWNERS"):
        with pytest.raises(LaneRefusedError):
            await service.commit_workspace(
                _PIN, _REPO, branch, "develop", item, "forge-ab", "write-prd", 2,
                _handoff("write-prd", "pass", ["docs/prd/forge-ab/1.md", bad]),
                {"docs/prd/forge-ab/1.md": prd + "x", bad: "x"},
            )  # fmt: skip
    assert await forge.read_tree_files(_REPO, branch) == files


def _signer_login() -> str:
    return "mandate-test[bot]"


async def test_the_pull_request_opens_ready_with_its_label_and_is_reused(
    forge: GitHubForgeService,
    sandbox_github: SandboxGitHub,
    run_namespace: RunNamespace,
    test_app_credentials: AppCredentials,
) -> None:
    service = ForgeService(forge)
    branch = run_namespace.branch("forge-b")
    item = f"wi-{run_namespace.run_id}"
    promoted = "# PRD\n\nPromoted.\n"
    prd = "docs/prd/forge-cd.md"
    handoff = _handoff(
        "write-prd", "pass", [prd],
        extra="",
    )  # fmt: skip
    committed = await service.commit_workspace(
        _PIN, _REPO, branch, "develop", item, "forge-cd", "write-prd", 1, handoff, {prd: promoted}
    )
    assert committed is not None
    with_forge = parse_handoff(
        "handoff:\n  contract: sdd-delivery/v3\n  stage: write-prd\n  outcome: pass\n"
        "  artifact: {path: docs/prd/forge-cd.md}\n  blockers: []\n  signals: {}\n"
        "  next_candidates: [run-readiness]\n  human_checkpoint: false\n  external_action: false\n"
        "  forge: {action: open_pr, draft: false, apply_labels: [prd/revised],"
        " title: 'prd: forge-cd', body-from: docs/prd/forge-cd.md}\n"
    )
    assert isinstance(with_forge, Handoff)
    pull = await service.open_pull_request(
        _PIN, _REPO, branch, "develop", item, "prd-pr-action", with_forge, promoted
    )
    sandbox_github.track_pull_request(_REPO, pull.number)
    assert pull.created and pull.head_sha == committed.sha
    again = await service.open_pull_request(
        _PIN, _REPO, branch, "develop", item, "prd-pr-action", with_forge, promoted
    )
    assert again.number == pull.number and not again.created

    token = test_app_credentials.installation_token((_REPO,))
    with httpx.Client(
        base_url="https://api.github.com/repos/drivestream-lab",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        body = client.get(f"/{_REPO}/pulls/{pull.number}").raise_for_status().json()
    assert body["draft"] is False and body["base"]["ref"] == "develop"
    assert [label["name"] for label in body["labels"]] == ["prd/revised"]

    wrong = with_forge.model_copy(
        update={
            "forge": (
                with_forge.forge.model_copy(update={"apply_labels": ("prd/revised", "prd-ok")})
                if with_forge.forge
                else None
            )
        }
    )
    with pytest.raises(LaneRefusedError):
        await service.open_pull_request(
            _PIN, _REPO, branch, "develop", item, "prd-pr-action", wrong, promoted
        )
