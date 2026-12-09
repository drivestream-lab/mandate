"""Read the pin from content handed in, and refuse a pin Mandate does not know (RTE-01, ER-09).

Pure: the caller reads workflow.yaml and delivery-contract.yaml at the pinned commit. Nothing
falls back to a default; every refusal names its cause.
"""

from collections.abc import Iterator

import yaml
from pydantic import ValidationError

from src.models.pin_models import (
    DeliveryContract,
    Pin,
    PinVersion,
    WorkflowDefinition,
    WorkflowNodeType,
)

KNOWN_PINS: dict[str, PinVersion] = {
    "v3.0.0-rc.7": PinVersion(
        tag="v3.0.0-rc.7",
        commit="7a1dd092ed75bf2535e961219ac2644601017855",
        contract="sdd-delivery/v3",
    ),
}
"""The pins Mandate can walk (plan D0). Any other tag, or this tag at another commit, is refused."""

WORKFLOW_FILE = "workflow.yaml"


class PinRefusedError(ValueError):
    """The pin is unknown, does not load, or does not hold together; the message is the cause."""


def known_pin(tag: str, commit: str) -> PinVersion:
    """The known pin for this tag at this commit, or a refusal."""
    version = KNOWN_PINS.get(tag)
    if version is None:
        raise PinRefusedError(f"pin {tag} is not a pin Mandate knows")
    if version.commit != commit:
        raise PinRefusedError(f"pin {tag} is at {version.commit}, not {commit}")
    return version


def read_pin(tag: str, commit: str, workflow_text: str, contract_text: str) -> Pin:
    """The pin at tag and commit from its two files' content, or a refusal naming every cause."""
    version = known_pin(tag, commit)
    workflow = _load(WorkflowDefinition, workflow_text, WORKFLOW_FILE)
    contract = _load(DeliveryContract, contract_text, "delivery-contract.yaml")
    causes = tuple(pin_refusals(version, workflow, contract))
    if causes:
        raise PinRefusedError("; ".join(causes))
    return Pin(version=version, workflow=workflow, contract=contract)


def _load[M: (WorkflowDefinition, DeliveryContract)](model: type[M], text: str, name: str) -> M:
    try:
        return model.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise PinRefusedError(f"{name} does not load: {error}") from error


def pin_refusals(
    version: PinVersion, workflow: WorkflowDefinition, contract: DeliveryContract
) -> Iterator[str]:
    """Every reason this workflow and contract are not the known pin, or do not hold together."""
    if contract.reference != version.contract:
        yield f"the contract is {contract.reference}, not {version.contract}"
    if workflow.contract != version.contract:
        yield f"the workflow is for {workflow.contract}, not {version.contract}"
    if contract.workflow != WORKFLOW_FILE:
        yield f"the contract names workflow {contract.workflow}, not {WORKFLOW_FILE}"
    for entry, node_id in sorted(workflow.entrypoints.items()):
        if node_id not in workflow.nodes:
            yield f"entrypoint {entry} starts at {node_id}, which is not a node"
    for node_id, node in sorted(workflow.nodes.items()):
        if node.type is not WorkflowNodeType.STOP and not node.outcomes:
            yield f"node {node_id} has no outcomes"
        for outcome, target in sorted(node.outcomes.items()):
            if target not in workflow.nodes:
                yield f"node {node_id} outcome {outcome} leads to {target}, which is not a node"
        if node.lane is not None and node.lane not in contract.lanes:
            yield f"node {node_id} is in lane {node.lane}, which the contract does not define"
        for artifact in node.produces:
            if artifact not in contract.artifacts:
                yield f"node {node_id} produces {artifact}, which the contract does not define"
        if node.forge is not None and node.forge.action is not None:
            if node.forge.action.value not in contract.forge_actions:
                yield f"node {node_id} asks the forge for {node.forge.action}, not a forge action"
        if node.type is WorkflowNodeType.EXTERNAL_ACTION and node.authorization is None:
            yield f"external action {node_id} has no authorization"
        handoff = node.handoff_from
        sources = handoff.items() if isinstance(handoff, dict) else [("", handoff)]
        for outcome, artifact in sources:
            if artifact is not None and artifact not in contract.artifacts:
                yield f"node {node_id} reads its handoff from {artifact}, not an artifact"
            if outcome and outcome not in node.outcomes:
                yield f"node {node_id} reads a handoff for {outcome}, which is not its outcome"
