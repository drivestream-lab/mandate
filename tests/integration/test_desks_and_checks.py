"""A desk worktree on a sandbox repo and the pin's check.py run on it (ADR-006, ADR-007).

Read-only against GitHub: the read App's token clones and fetches; nothing is pushed. The desk
root is a temporary folder. GITHUB_* and the sandbox owner come from .env.verify.
"""

import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest

from src.configs.base_settings import BaseSettings
from src.configs.github_settings import GitHubSettings
from src.infra_services.check_runner_service import CheckRunnerService
from src.infra_services.desk_service import DeskService
from src.infra_services.github_app_service import GitHubAppService
from src.models.desk_models import CheckVerdictType, Desk
from src.models.github_models import GitHubAppRoleType

_PROGRAMME = "mandate-sandbox"
_META = "mandate-sandbox-meta"


@pytest.fixture
async def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[Desk]:
    monkeypatch.setenv("DESK_ROOT", str(tmp_path / "desks"))
    BaseSettings.clear_instances()
    github = GitHubAppService()
    await github.initialize()
    token = await github.client(GitHubAppRoleType.READ).token()
    await github.close()
    desks = DeskService()
    await desks.initialize()
    initiative = f"INIT-CONTRACT-{uuid.uuid4().hex[:6].upper()}"
    prepared = await desks.prepare(
        _PROGRAMME, GitHubSettings.get_instance().owner, _META, initiative, "develop", token
    )
    yield prepared
    await desks.remove(_PROGRAMME, initiative, _META)


async def test_a_desk_is_a_worktree_on_the_initiative_branch(desk: Desk) -> None:
    assert desk.branch.startswith("initiative/INIT-CONTRACT-")
    assert (desk.path / ".git").is_file(), "a worktree's .git is a file pointing at the clone"
    assert (desk.path / "prayog-skills" / "scripts" / "check.py").is_file()
    desks = DeskService()
    (desk.path / "docs" / "probe file.md").write_text("probe\n", encoding="utf-8")
    changes = await desks.changes(desk)
    assert changes.written == ("docs/probe file.md",)
    assert changes.deleted == ()


async def test_check_py_on_the_desk_returns_a_typed_result(desk: Desk) -> None:
    runner = CheckRunnerService()
    initiative = desk.branch.removeprefix("initiative/")
    run = await runner.run_check(desk, "write-outline", initiative)
    assert run.result is not None and run.usage_refusal is None
    assert run.result.verdict is CheckVerdictType.FAIL
    assert run.result.node == "write-outline" and run.result.id == initiative
    refused = await runner.run_check(desk, "no-such-step", initiative)
    assert refused.result is None and refused.usage_refusal is not None
