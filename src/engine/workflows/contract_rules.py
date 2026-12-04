"""Pure rules for the pinned delivery contract: parse it, and refuse one Mandate cannot honour.

No IO: the caller reads the two files from the pinned ref. A contract is refused, with the cause,
when it is not for the pinned name, names a workflow file other than the one read, uses a block
Mandate cannot run, or has a merge gate that points at a decider or an upstream gate it does not
define, or lacks what prayog-skills v3.0.0-rc.5 gives the PRD lane: artifact lifecycles with the
step or gate that drops each walk-time paper, PRD candidates and the promoted PRD, the question
record with its options, and ready pull requests. A key the models do not describe is refused
by name when the file loads. Nothing falls back to a default.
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
PROMOTED_PRD_ARTIFACT = "prd"
"""The contract's artifact for the promoted PRD (docs/prd/{id}.md in rc.5): the only PRD a gate can
decide. write-prd, mode 3: "Copy that file to `docs/prd/{id}.md`"."""
PRD_CANDIDATE_ARTIFACT = "prd-candidate"
"""The contract's artifact for a PRD candidate (docs/prd/{id}/{n}.md in rc.5, n-max 4)."""
QUESTION_LOG_ARTIFACT = "question-log"
"""The readiness question record file (docs/readiness/{id}/questions.md in rc.5)."""
READINESS_ARTIFACTS = (QUESTION_LOG_ARTIFACT, "readiness-report")
QUESTION_FIELDS = (
    "question",
    "scenario",
    "example",
    "recommendation",
    "options",
    "raiser",
    "blocks",
    "answer",
    "round",
)
"""run-readiness: "Each row uses `records.question`", with the rc.5 fields including `options`."""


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


def _lifecycle_refusals(contract: DeliveryContract) -> Iterator[str]:
    """What rc.5 and after give the PRD lane, and what a walk-time paper's drop must agree with."""
    for name, artifact in sorted(contract.artifacts.items()):
        if artifact.lifecycle is None:
            yield f"artifact {name} has no lifetime setting"
        elif artifact.lifecycle is ArtifactLifecycleType.WALK_TIME and artifact.drop_at is None:
            yield f"walk-time artifact {name} has no drop-at"
    candidate = contract.artifacts.get(PRD_CANDIDATE_ARTIFACT)
    if candidate is None:
        yield f"the contract defines no {PRD_CANDIDATE_ARTIFACT} artifact"
    elif candidate.n_max is None:
        yield f"{PRD_CANDIDATE_ARTIFACT} has no n-max"
    if PROMOTED_PRD_ARTIFACT not in contract.artifacts:
        yield f"the contract defines no {PROMOTED_PRD_ARTIFACT} artifact"
    for name in READINESS_ARTIFACTS:
        if name not in contract.artifacts:
            yield f"the contract defines no {name} artifact"
    if contract.close is None:
        yield "the contract has no close rules, so nothing says which sign drops which papers"
    else:
        for drop_at, dropped in sorted(contract.close.drop.items()):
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
    question = contract.records.question
    if question is None:
        yield "the contract has no question record"
    else:
        for field in QUESTION_FIELDS:
            if field not in question.fields:
                yield f"the question record has no {field} field"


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


def readiness_paths(contract: DeliveryContract, initiative: str) -> ReadinessPaths:
    """The promoted PRD's path and the question record's path of one initiative, from the
    contract's artifact templates (`prd` and `question-log`). Raises ContractRefusedError when the
    contract lacks either or the id is not a plain id."""
    prd = contract.artifacts.get(PROMOTED_PRD_ARTIFACT)
    questions = contract.artifacts.get(QUESTION_LOG_ARTIFACT)
    if prd is None or questions is None:
        raise ContractRefusedError("the contract defines no prd or question-log artifact")
    try:
        return ReadinessPaths(
            initiative=initiative, prd_template=prd.path, questions_template=questions.path
        )
    except ValidationError as error:
        raise ContractRefusedError(
            f"the readiness paths cannot be derived ({len(error.errors())} problem(s))"
        ) from error
