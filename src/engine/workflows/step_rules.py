"""Pure rules for moving a work item through the pinned workflow.

No IO. The caller passes the loaded workflow and contract; nothing here names a node, role,
gate or artifact. A transition is allowed only along an outcome the current node defines, the
role for a skill is the one role card that holds it, a work item keeps the contract version it
started on, and an artifact is present only when it is at its contract path and passed its check.
"""

from collections.abc import Collection, Mapping

from src.models.contract_models import DeliveryContract, WorkflowDefinition, WorkflowNodeType
from src.models.step_models import (
    ArtifactCheck,
    ArtifactReport,
    StepAssignment,
    StepHandlerType,
    StopOrder,
    WorkItemPin,
)


class StepRefusedError(ValueError):
    """The step cannot be taken; the message is the cause. Nothing falls back to a default."""


def first_node(workflow: WorkflowDefinition, entrypoint: str) -> str:
    """The node an entrypoint starts at."""
    node = workflow.entrypoints.get(entrypoint)
    if node is None:
        raise StepRefusedError(f"the workflow has no entrypoint {entrypoint}")
    return node


def next_node(workflow: WorkflowDefinition, current: str, outcome: str) -> str:
    """Where an outcome of the current node leads; any other transition is refused."""
    node = workflow.nodes.get(current)
    if node is None:
        raise StepRefusedError(f"{current} is not a node of the pinned workflow")
    if node.type is WorkflowNodeType.STOP:
        raise StepRefusedError(f"{current} is a stop; nothing follows it")
    target = node.outcomes.get(outcome)
    if target is None:
        allowed = ", ".join(sorted(node.outcomes))
        raise StepRefusedError(f"{current} has no outcome {outcome}; its outcomes are {allowed}")
    if target not in workflow.nodes:
        raise StepRefusedError(
            f"{current} outcome {outcome} leads to {target}, which is not a node"
        )
    return target


def role_for_skill(skill: str, role_skills: Mapping[str, tuple[str, ...]]) -> str:
    """The one role whose card holds the skill; none or more than one is refused."""
    holders = sorted(role for role, skills in role_skills.items() if skill in skills)
    if not holders:
        raise StepRefusedError(f"no role card holds the skill {skill}")
    if len(holders) > 1:
        raise StepRefusedError(f"more than one role holds the skill {skill}: {', '.join(holders)}")
    return holders[0]


def assign_node(
    workflow: WorkflowDefinition, node_id: str, role_skills: Mapping[str, tuple[str, ...]]
) -> StepAssignment:
    """Who a node goes to: the skill's role, a gate's decider or an action's owner.

    Only a skill step starts by itself; a gate waits for its decider and an external action for
    its owner, so neither is started without a person or a gate holder acting.
    """
    node = workflow.nodes.get(node_id)
    if node is None:
        raise StepRefusedError(f"{node_id} is not a node of the pinned workflow")
    if node.type is WorkflowNodeType.SKILL:
        role = role_for_skill(node_id, role_skills)
        return StepAssignment(
            node=node_id, handler=StepHandlerType.ROLE_AGENT, holder=role, starts_automatically=True
        )
    if node.type is WorkflowNodeType.GATE:
        if not node.decider:
            raise StepRefusedError(f"gate {node_id} has no decider")
        return StepAssignment(
            node=node_id,
            handler=StepHandlerType.GATE_DECIDER,
            holder=node.decider,
            starts_automatically=False,
        )
    if node.type is WorkflowNodeType.EXTERNAL_ACTION:
        if not node.owner:
            raise StepRefusedError(f"external action {node_id} has no owner")
        return StepAssignment(
            node=node_id,
            handler=StepHandlerType.ACTION_OWNER,
            holder=node.owner,
            starts_automatically=False,
        )
    return StepAssignment(
        node=node_id, handler=StepHandlerType.NONE, holder=None, starts_automatically=False
    )


def require_same_pin(started_on: WorkItemPin, current: WorkItemPin) -> None:
    """A work item finishes on the contract tag and commit it started on."""
    if started_on != current:
        raise StepRefusedError(
            f"the work item started on {started_on.tag} at {started_on.commit}, "
            f"not {current.tag} at {current.commit}"
        )


def artifact_path(contract: DeliveryContract, artifact: str, item_id: str) -> str:
    """The contract's path for an artifact of the item."""
    spec = contract.artifacts.get(artifact)
    if spec is None:
        raise StepRefusedError(f"the contract does not define the artifact {artifact}")
    return spec.path.replace("{id}", item_id)


def check_produced(
    workflow: WorkflowDefinition,
    contract: DeliveryContract,
    node_id: str,
    item_id: str,
    paths_found: Collection[str],
    paths_failing_schema: Collection[str] = (),
) -> ArtifactReport:
    """What a node was to produce and what is there; absent or schema-failing output is missing."""
    node = workflow.nodes.get(node_id)
    if node is None:
        raise StepRefusedError(f"{node_id} is not a node of the pinned workflow")
    checks: list[ArtifactCheck] = []
    for artifact in node.produces:
        path = artifact_path(contract, artifact, item_id)
        checks.append(
            ArtifactCheck(
                artifact=artifact,
                path=path,
                present=path in paths_found,
                valid=path not in paths_failing_schema,
            )
        )
    return ArtifactReport(node=node_id, checks=tuple(checks))


def require_stoppable(finished: bool, order: StopOrder) -> StopOrder:
    """A work item that already finished or stopped cannot be stopped again."""
    if finished:
        raise StepRefusedError("the work item has already finished or stopped")
    return order
