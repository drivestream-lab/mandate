"""The real pinned workflow, read through the production repository access, is honoured."""

import pytest

from src.engine.workflows.contract_rules import (
    CONTRACT_PATH,
    WORKFLOW_PATH,
    contract_refusals,
    parse_contract,
    parse_workflow,
)
from src.engine.workflows.step_rules import StepRefusedError, check_produced, first_node, next_node
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.models.contract_models import DeliveryContract, WorkflowDefinition
from src.models.step_models import ArtifactKindType
from tests.unit.engine.workflows.step_support import (
    assert_every_move_lands_on_the_nodes_own_outcome_or_is_refused,
)

pytestmark = pytest.mark.req("REQ-23")

_SKILLS_REPO = "drivestream-lab/prayog-skills"
_TAG = "v3.0.0-rc.1"


async def _pinned(
    access: GitHubRepositoryAccessService,
) -> tuple[DeliveryContract, WorkflowDefinition]:
    commit = await access.resolve_commit(_SKILLS_REPO, _TAG)
    contract = parse_contract(await access.read_file(_SKILLS_REPO, CONTRACT_PATH, commit))
    workflow = parse_workflow(await access.read_file(_SKILLS_REPO, WORKFLOW_PATH, commit))
    return contract, workflow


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


async def test_every_defined_outcome_of_the_pinned_workflow_lands_on_its_node_and_any_other_is_refused(
    repository_access: GitHubRepositoryAccessService,
) -> None:
    _, workflow = await _pinned(repository_access)

    results = [
        assert_every_move_lands_on_the_nodes_own_outcome_or_is_refused(workflow, node, outcome)
        for node, definition in workflow.nodes.items()
        for outcome in [*definition.outcomes, "no-such-outcome"]
    ]

    assert results.count(True) == sum(len(n.outcomes) for n in workflow.nodes.values())
    assert results.count(False) == len(workflow.nodes)


async def test_every_artifact_a_pinned_step_produces_is_a_per_item_file_a_pull_request_or_refused(
    repository_access: GitHubRepositoryAccessService,
) -> None:
    contract, workflow = await _pinned(repository_access)
    kinds: set[ArtifactKindType] = set()
    refused: set[str] = set()

    for node_id, node in workflow.nodes.items():
        for artifact in node.produces:
            try:
                report = check_produced(workflow, contract, node_id, "INIT-7", [])
            except StepRefusedError as error:
                assert "non-file artifact not supported until W3" in str(error)
                refused.add(artifact)
                continue
            [check] = [c for c in report.checks if c.artifact == artifact]
            kinds.add(check.kind)
            if check.kind is ArtifactKindType.FILE:
                assert "INIT-7" in check.path
                assert "{id}" not in check.path
            assert artifact in report.missing

    assert kinds == {ArtifactKindType.FILE, ArtifactKindType.PULL_REQUEST}
    assert refused <= {"evidence", "deployment"}
