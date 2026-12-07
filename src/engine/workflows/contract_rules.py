"""Pure rules for the pinned delivery contract: parse it, and refuse one Mandate cannot honour.

No IO: the caller reads the two files from the pinned ref. A contract is refused, with the cause,
when it is not for the pinned name, names a workflow file other than the one read, uses a block
Mandate cannot run, or has a merge gate that points at a decider or an upstream gate it does not
define, or whose parts do not agree: a walk-time paper with no drop point, a drop point that no
workflow step and outcome carries out, a handoff read from an artifact the contract lacks, or a
pull request asked for as a draft. A key the rc.7 models do not describe is refused by name when
the file loads. Nothing falls back to a default.
"""

from collections.abc import Iterator

import yaml
from pydantic import ValidationError

from src.models.readiness_models import ReadinessPaths
from src.models.contract_models import (
    ArtifactLifecycleType,
    DeliveryContract,
    GraphBlock,
    WorkflowDefinition,
    WorkflowNodeType,
)

SUPPORTED_BLOCKS = frozenset({"step", "review", "gate", "parallel", "loop", "stop"})
"""The block types Mandate's step engine can run; a contract that needs another is refused."""
CONTRACT_PATH = "delivery-contract.yaml"
WORKFLOW_PATH = "workflow.yaml"


class ContractRefusedError(ValueError):
    """The contract or workflow cannot be loaded or honoured; the message is the cause."""


def parse_contract(text: str) -> DeliveryContract:
    try:
        return DeliveryContract.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise ContractRefusedError(f"the delivery contract does not load: {error}") from error


def parse_workflow(text: str) -> WorkflowDefinition:
    try:
        return WorkflowDefinition.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise ContractRefusedError(f"the workflow does not load: {error}") from error


def contract_refusals(
    contract: DeliveryContract, workflow: WorkflowDefinition, pinned_contract: str
) -> tuple[str, ...]:
    """Every reason Mandate refuses this contract and workflow for the programme's pin."""
    causes: list[str] = []
    if contract.reference != pinned_contract:
        causes.append(
            f"the contract at the pinned ref is {contract.reference}, not {pinned_contract}"
        )
    if workflow.contract != pinned_contract:
        causes.append(f"the workflow is for {workflow.contract}, not {pinned_contract}")
    if contract.workflow != WORKFLOW_PATH:
        causes.append(f"the contract names workflow file {contract.workflow}, not {WORKFLOW_PATH}")
    needed = {*contract.blocks, *_graph_blocks(workflow)}
    for block in sorted(needed - SUPPORTED_BLOCKS):
        causes.append(f"the contract needs block {block}, which Mandate does not have")
    for gate_id, gate in sorted(contract.merge_gates.items()):
        if gate.decider not in contract.roles.deciders:
            causes.append(
                f"merge gate {gate_id} has decider {gate.decider}, which is not a decider"
            )
        if gate.upstream is not None and gate.upstream not in contract.merge_gates:
            causes.append(f"merge gate {gate_id} has upstream {gate.upstream}, which is not a gate")
    causes.extend(_node_refusals(contract, workflow))
    causes.extend(_lifecycle_refusals(contract))
    causes.extend(_drop_point_refusals(contract, workflow))
    causes.extend(_ready_pull_request_refusals(workflow))
    cycle = _upstream_cycle(contract)
    if cycle:
        causes.append(f"merge gates follow each other in a cycle: {' -> '.join(cycle)}")
    return tuple(causes)


def _node_refusals(contract: DeliveryContract, workflow: WorkflowDefinition) -> Iterator[str]:
    """Every node that points nowhere, names an unknown artifact or decider, or lacks its part."""
    for entry, node_id in sorted(workflow.entrypoints.items()):
        if node_id not in workflow.nodes:
            yield f"entrypoint {entry} starts at {node_id}, which is not a node"
    for node_id, node in sorted(workflow.nodes.items()):
        if node.type is WorkflowNodeType.STOP:
            if node.outcomes:
                yield f"stop node {node_id} has outcomes"
            if not node.reason:
                yield f"stop node {node_id} has no reason"
            continue
        if not node.outcomes:
            yield f"node {node_id} has no outcomes"
        for outcome, target in sorted(node.outcomes.items()):
            if target not in workflow.nodes:
                yield f"node {node_id} outcome {outcome} leads to {target}, which is not a node"
        for artifact in node.produces:
            if artifact not in contract.artifacts:
                yield f"node {node_id} produces {artifact}, which the contract does not define"
        if node.type is WorkflowNodeType.GATE and node.decider not in contract.roles.deciders:
            yield f"gate node {node_id} has decider {node.decider}, which is not a decider"
        if node.type is WorkflowNodeType.EXTERNAL_ACTION and not node.owner:
            yield f"external action {node_id} has no owner"
        if node.lane is not None and node.lane not in contract.lanes:
            yield f"node {node_id} is in lane {node.lane}, which the contract does not define"
        handoff = node.handoff_from
        sources = handoff.items() if isinstance(handoff, dict) else [("", handoff)]
        for outcome, artifact in sorted((o, a) for o, a in sources if a is not None):
            if artifact not in contract.artifacts:
                yield f"node {node_id} reads its handoff from {artifact}, which is not an artifact"
            if outcome and outcome not in node.outcomes:
                yield f"node {node_id} reads a handoff for {outcome}, which is not its outcome"


def _lifecycle_refusals(contract: DeliveryContract) -> Iterator[str]:
    """What every artifact's lifetime and every close.drop entry must agree with. Nothing here asks
    for a particular artifact: the lanes' own artifacts are the pin's business."""
    for name, artifact in sorted(contract.artifacts.items()):
        if artifact.lifecycle is ArtifactLifecycleType.WALK_TIME and artifact.drop_at is None:
            yield f"walk-time artifact {name} has no drop-at"
        if "{n}" in artifact.path and artifact.n_max is None:
            yield f"artifact {name} is numbered ({{n}}) but has no n-max"
    for drop_at, dropped in sorted(contract.close.drop.items()):
        if drop_at not in contract.close.drop_points:
            yield f"close drops papers at {drop_at}, which no drop point carries out"
        for name in dropped:
            if _is_superseded_paper(contract, name):
                continue
            artifact = contract.artifacts.get(name)
            if artifact is None:
                yield f"close drops {name} at {drop_at}, which is not an artifact"
            elif artifact.drop_at != drop_at:
                yield (
                    f"close drops {name} at {drop_at}, but the artifact says it is "
                    f"dropped at {artifact.drop_at}"
                )


def _drop_point_refusals(contract: DeliveryContract, workflow: WorkflowDefinition) -> Iterator[str]:
    """Each drop point is carried out by one workflow node and one of its outcomes."""
    for point, step in sorted(contract.close.drop_points.items()):
        node = workflow.nodes.get(step.node)
        if node is None:
            yield f"drop point {point} is carried out by {step.node}, which is not a node"
        elif step.outcome not in node.outcomes:
            yield f"drop point {point} names outcome {step.outcome}, which {step.node} lacks"


_SUPERSEDED_PREFIX = "superseded-"


def _is_superseded_paper(contract: DeliveryContract, name: str) -> bool:
    """`superseded-{artifact}` (rc.6) names the earlier copy an artifact with a
    `supersedes-field` replaces; it is dropped at a sign, but it is not an artifact of its own."""
    if not name.startswith(_SUPERSEDED_PREFIX):
        return False
    base = contract.artifacts.get(name.removeprefix(_SUPERSEDED_PREFIX))
    return base is not None and base.supersedes_field is not None


def _ready_pull_request_refusals(workflow: WorkflowDefinition) -> Iterator[str]:
    """Gate pull requests open ready (rc.4 and after): a node that asks forge for a draft is
    refused."""
    for node_id, node in sorted(workflow.nodes.items()):
        if node.forge is not None and node.forge.draft is not False and node.forge.action:
            yield f"node {node_id} does not ask for a ready pull request (forge draft is not false)"


def _upstream_cycle(contract: DeliveryContract) -> tuple[str, ...]:
    """The gates of the first upstream cycle found, in order and closed on the first, or none."""
    gates = contract.merge_gates
    for start in sorted(gates):
        seen: list[str] = []
        current: str | None = start
        while current is not None and current in gates:
            if current in seen:
                return (*seen[seen.index(current) :], current)
            seen.append(current)
            current = gates[current].upstream
    return ()


def _graph_blocks(workflow: WorkflowDefinition) -> Iterator[str]:
    for kind in workflow.kinds.values():
        yield from _walk(kind.graph)


def _walk(blocks: tuple[GraphBlock, ...]) -> Iterator[str]:
    for block in blocks:
        yield block.block
        yield from _walk(block.body)


def readiness_paths(
    contract: DeliveryContract, initiative: str, promoted: str, questions: str
) -> ReadinessPaths:
    """The promoted artifact's path and the question record's path of one initiative, from the
    contract's templates of the two artifacts the forge policy names for the gate. Raises
    ContractRefusedError when the contract lacks either or the id is not a plain id."""
    promoted_artifact = contract.artifacts.get(promoted)
    questions_artifact = contract.artifacts.get(questions)
    if promoted_artifact is None or questions_artifact is None:
        raise ContractRefusedError(f"the contract defines no {promoted} or {questions} artifact")
    try:
        return ReadinessPaths(
            initiative=initiative,
            prd_template=promoted_artifact.path,
            questions_template=questions_artifact.path,
        )
    except ValidationError as error:
        raise ContractRefusedError(
            f"the readiness paths cannot be derived ({len(error.errors())} problem(s))"
        ) from error
