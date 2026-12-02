"""Contract: Mandate's repository access reads files, resolves tags and names its failures."""

import pytest

from src.business_services.programmes.programme_from_meta_service import RepositoryAccessError
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService

pytestmark = [pytest.mark.req("REQ-22"), pytest.mark.req("REQ-24")]

_SKILLS = "drivestream-lab/prayog-skills"
_PINNED_TAG = "v3.0.0-rc.5"
_PINNED_COMMIT = "3a49701611845681cb1aa2f3d7799a368c1da271"


async def test_the_meta_repos_harness_pin_is_read_at_develop(
    repository_access: GitHubRepositoryAccessService,
) -> None:
    text = await repository_access.read_file("mandate-sandbox-meta", ".harness-pin.yaml", "develop")

    assert "delivery_contract: sdd-delivery/v3" in text
    assert f"ref: {_PINNED_TAG}" in text


async def test_the_pinned_tag_resolves_to_its_commit_and_the_workflow_reads_there(
    repository_access: GitHubRepositoryAccessService,
) -> None:
    commit = await repository_access.resolve_commit(_SKILLS, _PINNED_TAG)
    text = await repository_access.read_file(_SKILLS, "workflow.yaml", commit)

    assert commit == _PINNED_COMMIT
    assert "contract: sdd-delivery/v3" in text


async def test_a_tag_that_does_not_exist_is_refused_with_githubs_answer(
    repository_access: GitHubRepositoryAccessService,
) -> None:
    with pytest.raises(RepositoryAccessError, match="cannot be resolved: GitHub answered 422"):
        await repository_access.resolve_commit(_SKILLS, "v9.9.9")


async def test_a_file_that_does_not_exist_and_a_repo_that_does_not_exist_are_refused(
    repository_access: GitHubRepositoryAccessService,
) -> None:
    with pytest.raises(RepositoryAccessError, match="404"):
        await repository_access.read_file(_SKILLS, "no-such-file.yaml", _PINNED_COMMIT)
    with pytest.raises(RepositoryAccessError, match="404"):
        await repository_access.check_access("mandate-no-such-repo")
    await repository_access.check_access("mandate-sandbox-meta")
