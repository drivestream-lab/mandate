"""A person's push goes only to the item's own work branch, never the base; a path that is, or sits
behind, a symlink in the desk is refused (real filesystem)."""

from pathlib import Path

import pytest

from src.business_services.lane.forge_service import ForgeService, StagedFromType, symlinked_paths
from src.configs.github_app_settings import GitHubAppSettings
from src.engine.lane.lane_rules import LaneRefusedError
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.infra_services.github_forge_service import GitHubForgeService
from src.models.contract_models import PinnedContract

pytestmark = pytest.mark.req("REQ-23")

_FIXTURES = Path(__file__).parents[3] / "fixtures" / "lane-rc7"
_PIN = PinnedContract(
    repo="prayog-skills",
    ref="v3.0.0-rc.7",
    commit="7a1dd092ed75bf2535e961219ac2644601017855",
    contract=parse_contract((_FIXTURES / "delivery-contract.yaml").read_text()),
    workflow=parse_workflow((_FIXTURES / "workflow.yaml").read_text()),
)


def test_a_file_symlink_and_a_file_behind_a_symlinked_folder_are_refused(tmp_path: Path) -> None:
    desk, outside = tmp_path / "desk", tmp_path / "outside"
    (desk / "docs").mkdir(parents=True)
    outside.mkdir()
    (outside / "secret.md").write_text("x")
    (desk / "docs" / "real.md").write_text("ok")
    (desk / "docs" / "link.md").symlink_to(outside / "secret.md")
    (desk / "linked").symlink_to(outside, target_is_directory=True)
    paths = ("docs/real.md", "docs/link.md", "linked/secret.md", "docs/absent.md")
    assert symlinked_paths(desk, paths) == (
        "docs/link.md is or sits behind a symlink",
        "linked/secret.md is or sits behind a symlink",
    )
    assert symlinked_paths(StagedFromType.ISSUE_DOCUMENTS, paths) == ()


async def test_a_push_to_the_base_or_another_branch_is_refused_before_anything_is_sent(
    tmp_path: Path,
) -> None:
    settings = GitHubAppSettings(
        app_id_file=tmp_path / "id",
        installation_id_file=tmp_path / "installation",
        private_key_file=tmp_path / "key",
    )
    service = ForgeService(GitHubForgeService(settings, settings))
    kind = next(iter(_PIN.contract.kinds))
    for branch in ("develop", "someone-elses-branch", f"{kind}/other-item"):
        with pytest.raises(LaneRefusedError):
            await service.push_desk(
                _PIN, "repo", branch, "develop", "wi", kind, "item-one", "write-prd", 1, 1,
                {"docs/x.md": "x"}, (), tmp_path,
            )  # fmt: skip


async def test_a_delete_behind_a_symlinked_folder_is_refused(tmp_path: Path) -> None:
    desk, outside = tmp_path / "desk", tmp_path / "outside"
    desk.mkdir()
    outside.mkdir()
    (desk / "linked").symlink_to(outside, target_is_directory=True)
    settings = GitHubAppSettings(
        app_id_file=tmp_path / "id",
        installation_id_file=tmp_path / "installation",
        private_key_file=tmp_path / "key",
    )
    service = ForgeService(GitHubForgeService(settings, settings))
    kind = next(iter(_PIN.contract.kinds))
    with pytest.raises(LaneRefusedError, match="linked/gone.md is or sits behind a symlink"):
        await service.push_desk(
            _PIN, "repo", f"{kind}/item-one", "develop", "wi", kind, "item-one", "write-prd", 1, 1,
            {}, ("linked/gone.md",), desk,
        )  # fmt: skip
