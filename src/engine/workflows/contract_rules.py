"""Pure rules for the pinned delivery contract: parse it, and refuse one Mandate cannot honour.

No IO: the caller reads the two files from the pinned ref. A contract is refused, with the cause,
when it is not for the pinned name, names a workflow file other than the one read, uses a block
Mandate cannot run, or has a merge gate that points at a decider or an upstream gate it does not
define. Nothing falls back to a default.
"""

from collections.abc import Iterator

import yaml
from pydantic import ValidationError

from src.models.contract_models import (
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
