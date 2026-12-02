"""Contract: the real prayog-skills v3.0.0-rc.5 files load through the production repository
access into models that refuse unknown fields, and pass every rule Mandate applies to the PRD
lane (artifact lifecycles, PRD candidates and promotion, the question record with options, ready
pull requests, the ground-prd node)."""

import pytest

from src.engine.workflows.contract_rules import (
    CONTRACT_PATH,
    PRD_CANDIDATE_ARTIFACT,
    PROMOTED_PRD_ARTIFACT,
    WORKFLOW_PATH,
    contract_refusals,
    parse_contract,
    parse_workflow,
)
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.models.contract_models import ArtifactLifecycleType

pytestmark = [pytest.mark.req("REQ-22"), pytest.mark.req("REQ-32"), pytest.mark.req("REQ-123")]

_SKILLS = "drivestream-lab/prayog-skills"
_PINNED_COMMIT = "3a49701611845681cb1aa2f3d7799a368c1da271"


async def test_the_real_rc5_files_load_and_the_prd_lane_is_as_the_skills_define_it(
    repository_access: GitHubRepositoryAccessService,
) -> None:
    contract = parse_contract(
        await repository_access.read_file(_SKILLS, CONTRACT_PATH, _PINNED_COMMIT)
    )
    workflow = parse_workflow(
        await repository_access.read_file(_SKILLS, WORKFLOW_PATH, _PINNED_COMMIT)
    )

    assert contract_refusals(contract, workflow, "sdd-delivery/v3") == ()
    candidate = contract.artifacts[PRD_CANDIDATE_ARTIFACT]
    assert (candidate.path, candidate.n_max, candidate.drop_at) == (
        "docs/prd/{id}/{n}.md",
        4,
        "promote",
    )
    promoted = contract.artifacts[PROMOTED_PRD_ARTIFACT]
    assert promoted.path == "docs/prd/{id}.md"
    assert promoted.lifecycle is ArtifactLifecycleType.WALK_TIME
    assert contract.close is not None
    assert contract.close.drop["prd-gate"] == ("readiness-report", "question-log")
    assert contract.records.question is not None
    assert "options" in contract.records.question.fields
    assert "ground-prd" in workflow.nodes
    assert workflow.nodes["prd-pr-action"].forge is not None
    assert workflow.nodes["prd-pr-action"].forge.draft is False
