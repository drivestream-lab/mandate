"""Pure rules for moving a work item through the pinned workflow.

No IO. The caller passes the loaded workflow and contract; nothing here names a node, role,
gate or artifact. A transition is allowed only along an outcome the current node defines, the
role for a skill is the one role card that holds it, a work item keeps the contract version it
started on, and an artifact is present only when it is at its contract path and passed its check.
"""

import re
from collections.abc import Collection, Mapping

from src.models.contract_models import DeliveryContract, WorkflowDefinition, WorkflowNodeType
from src.models.step_models import (
    ArtifactCheck,
    ArtifactKindType,
    ArtifactReport,
    PullRequestRef,
    StepAssignment,
    StepHandlerType,
    StopOrder,
    WorkItemPin,
)


_ITEM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_PULL_REQUEST_PATH = "pull-request"
_UNSUPPORTED_PATHS = frozenset({"mandate-verify-bundle", "github-deployment"})
_NON_FILE_REFUSAL = "non-file artifact not supported until W3"
_LEDGER_RECORDED = frozenset({"decision"})
"""Pull-request artifacts that also need the gate's decision recorded in the ledger (lead decision)."""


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


def require_item_id(item_id: str) -> str:
    """An item id goes into paths, so it must be one plain name: no separators, dots-only or controls."""
    if not _ITEM_ID.fullmatch(item_id) or ".." in item_id:
        raise StepRefusedError(f"{item_id!r} is not a usable work item id")
    return item_id


def artifact_path(contract: DeliveryContract, artifact: str, item_id: str) -> str:
    """The contract's file path for an artifact of the item; a non-file artifact has none."""
    spec = contract.artifacts.get(artifact)
    if spec is None:
        raise StepRefusedError(f"the contract does not define the artifact {artifact}")
    if spec.path in _UNSUPPORTED_PATHS:
        raise StepRefusedError(f"{artifact}: {_NON_FILE_REFUSAL}")
    if spec.path == _PULL_REQUEST_PATH:
        raise StepRefusedError(f"{artifact} is a pull request, not a file")
    return spec.path.replace("{id}", require_item_id(item_id))


def check_produced(
    workflow: WorkflowDefinition,
    contract: DeliveryContract,
    node_id: str,
    item_id: str,
    paths_found: Collection[str],
    paths_failing_schema: Collection[str] = (),
    pull_requests: Collection[PullRequestRef] = (),
    decision_recorded: bool = False,
) -> ArtifactReport:
    """What a node was to produce and what is there.

    A file artifact is present at its contract path for the item. A pull-request artifact is
    present only through a pull request reference for this item and this step; the literal path
    never counts, and a decision also needs the gate's recorded decision. A verify bundle or
    deployment is refused until W3. Absent or schema-failing output counts as missing.
    """
    node = workflow.nodes.get(node_id)
    if node is None:
        raise StepRefusedError(f"{node_id} is not a node of the pinned workflow")
    require_item_id(item_id)
    has_pull_request = any(r.item_id == item_id and r.node == node_id for r in pull_requests)
    checks: list[ArtifactCheck] = []
    for artifact in node.produces:
        spec = contract.artifacts.get(artifact)
        if spec is not None and spec.path == _PULL_REQUEST_PATH:
            checks.append(
                ArtifactCheck(
                    artifact=artifact,
                    kind=ArtifactKindType.PULL_REQUEST,
                    path=_PULL_REQUEST_PATH,
                    present=has_pull_request
                    and (decision_recorded or artifact not in _LEDGER_RECORDED),
                    valid=True,
                )
            )
            continue
        path = artifact_path(contract, artifact, item_id)
        checks.append(
            ArtifactCheck(
                artifact=artifact,
                kind=ArtifactKindType.FILE,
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
