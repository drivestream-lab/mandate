"""The real pinned workflow, read through the production repository access, is honoured."""

import pytest

from src.engine.workflows.contract_rules import (
    CONTRACT_PATH,
    WORKFLOW_PATH,
    contract_refusals,
    parse_contract,
    parse_workflow,
)
from src.engine.workflows.step_rules import first_node, next_node
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService

pytestmark = pytest.mark.req("REQ-23")

_SKILLS_REPO = "drivestream-lab/prayog-skills"
_TAG = "v3.0.0-rc.1"


async def test_the_pinned_release_has_no_refusal_and_its_entrypoints_and_outcomes_resolve(
    repository_access: GitHubRepositoryAccessService,
) -> None:
    commit = await repository_access.resolve_commit(_SKILLS_REPO, _TAG)
    contract = parse_contract(
        await repository_access.read_file(_SKILLS_REPO, CONTRACT_PATH, commit)
    )
    workflow = parse_workflow(
        await repository_access.read_file(_SKILLS_REPO, WORKFLOW_PATH, commit)
    )

    assert contract_refusals(contract, workflow, "sdd-delivery/v3") == ()
    assert first_node(workflow, "meta-pm") == "write-outline"
    assert next_node(workflow, "write-outline", "pass") == "outline"
    assert workflow.nodes["outline"].decider == "intent-decider"
