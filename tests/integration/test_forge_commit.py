"""Mandate's forge App commits a desk's files through the Git Data API and the desk follows the
commit (HND-03, ADR-006, ADR-007), on the sandbox meta repo. The branch is a throwaway initiative
branch, deleted at the end; the desk is in a temporary folder."""

import uuid
from pathlib import Path

import pytest

from src.configs.base_settings import BaseSettings
from src.configs.github_settings import GitHubSettings
from src.infra_services.desk_service import DeskService, initiative_branch
from src.infra_services.github_app_service import GitHubAppService
from src.models.github_models import GitHubAppRoleType

_PROGRAMME = "mandate-sandbox"
_META = "mandate-sandbox-meta"


@pytest.mark.req("HND-03")
async def test_the_forge_commits_the_desk_and_the_desk_follows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DESK_ROOT", str(tmp_path / "desks"))
    BaseSettings.clear_instances()
    github = GitHubAppService()
    await github.initialize()
    desks = DeskService()
    await desks.initialize()
    forge = github.client(GitHubAppRoleType.FORGE)
    initiative = f"INIT-FORGE-{uuid.uuid4().hex[:6].upper()}"
    branch = initiative_branch(initiative)
    base = await forge.branch_ref(_META, "develop")
    assert base is not None
    await forge.create_branch(_META, branch, base.object.sha)
    try:
        token = await github.client(GitHubAppRoleType.READ).token()
        desk = await desks.prepare(
            _PROGRAMME, GitHubSettings.get_instance().owner, _META, initiative, "develop", token
        )
        assert desk.head == base.object.sha
        path = f"docs/outline/{initiative}.md"
        (desk.path / "docs" / "outline").mkdir(parents=True, exist_ok=True)
        (desk.path / path).write_text("# probe\n", encoding="utf-8")
        assert (await desks.changes(desk)).written == (path,)
        sha = await forge.commit_files(
            _META,
            branch,
            desk.head,
            {path: desks.read_file(desk, path)},
            [],
            f"{initiative}: forge commit probe",
        )
        followed = await desks.follow(desk, token)
        assert followed.head == sha != base.object.sha
        changes = await desks.changes(followed)
        assert changes.written == () and changes.deleted == ()
        remote = await forge.branch_ref(_META, branch)
        assert remote is not None and remote.object.sha == sha
    finally:
        await forge.delete_branch(_META, branch)
        await desks.remove(_PROGRAMME, initiative, _META)
        await github.close()
