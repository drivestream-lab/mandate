"""Reads Mandate's forge policy and checks it against the pin. Pure: no IO.

Every node, artifact, drop point and outcome the policy names must be the pin's: a policy that names
something the pin does not have is refused by name, so a typo can never quietly disable a rule.
"""

import re
from collections.abc import Iterable

import yaml
from pydantic import ValidationError

from src.engine.lane.lane_rules import LaneRefusedError
from src.models.contract_models import DeliveryContract, WorkflowDefinition, WorkflowNodeType
from src.models.policy_models import DeliveryAuthority, ForgePolicy


def parse_forge_policy(text: str) -> ForgePolicy:
    try:
        return ForgePolicy.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise LaneRefusedError("the forge policy does not load") from error


def parse_delivery_authority(text: str) -> DeliveryAuthority:
    """The delivery-authority policy. A call on the person floor can never be the coordinator's:
    a policy that lets it decide one is refused, and so is one that does not load."""
    try:
        policy = DeliveryAuthority.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise LaneRefusedError("the delivery-authority policy does not load") from error
    floor = {f.value for f in policy.person_floor}
    crossing = [a.value for a in policy.coordinator.decides if a.value in floor]
    if crossing:
        raise LaneRefusedError(
            "the delivery-authority policy lets the coordinator decide what is on the person "
            "floor: " + ", ".join(crossing)
        )
    return policy


def coordinator_may_decide(
    policy: DeliveryAuthority, option: str, for_person: bool, calls_so_far: int
) -> bool:
    """Whether the coordinator's chosen option is carried out without a person: an action it may
    decide (an option id names its action before any `-`), not marked as a person's, within its
    calls for the item."""
    action = option.split("-", 1)[0]
    return (
        not for_person
        and calls_so_far < policy.coordinator.max_calls_per_item
        and action in {a.value for a in policy.coordinator.decides}
        and action not in {f.value for f in policy.person_floor}
    )


def forge_policy_refusals(
    policy: ForgePolicy, contract: DeliveryContract, workflow: WorkflowDefinition
) -> tuple[str, ...]:
    """Every name in the policy that the pin does not have."""
    found: list[str] = []
    drops = contract.close.drop if contract.close else {}
    for node_id, writes in sorted(policy.writes.items()):
        if node_id not in workflow.nodes:
            found.append(f"the policy writes for {node_id}, which is not a node of the pin")
        for name in writes.also_produces:
            if name not in contract.artifacts:
                found.append(f"{node_id} also produces {name}, which is not an artifact")
        for rule in writes.drops:
            if rule.when_writes not in contract.artifacts:
                found.append(f"{node_id} drops when writing {rule.when_writes}, not an artifact")
            if rule.at not in drops:
                found.append(f"{node_id} drops at {rule.at}, which is not a close.drop point")
    for gate_id, gate in sorted(policy.gates.items()):
        node = workflow.nodes.get(gate_id)
        if node is None or node.type is not WorkflowNodeType.GATE:
            found.append(f"the policy checks gate {gate_id}, which is not a gate of the pin")
        for name in (gate.promoted, gate.questions):
            if name not in contract.artifacts:
                found.append(f"gate {gate_id} names {name}, which is not an artifact")
        if gate.drops_at is not None and gate.drops_at not in drops:
            found.append(f"gate {gate_id} drops at {gate.drops_at}, not a close.drop point")
    ids = policy.initiative_ids
    if ids is not None:
        try:
            if re.fullmatch(ids.pattern, ids.format.format(n=1)) is None:
                found.append("initiative_ids: the format does not make an id the pattern accepts")
        except (re.error, KeyError, IndexError, ValueError):
            found.append("initiative_ids: the format or the pattern does not load")
    actions = [n for n in workflow.nodes.values() if n.type is WorkflowNodeType.EXTERNAL_ACTION]
    if any(policy.outcomes.action_done not in n.outcomes for n in actions):
        found.append(f"action_done {policy.outcomes.action_done} is not an outcome of every action")
    merging = [n for n in workflow.nodes.values() if n.type is WorkflowNodeType.GATE and n.merge]
    if any(policy.outcomes.merge_on not in n.outcomes for n in merging):
        found.append(f"merge_on {policy.outcomes.merge_on} is not an outcome of every merge gate")
    return tuple(found)


def hop_drops(
    policy: ForgePolicy, node_id: str, written: Iterable[str], artifact_of: dict[str, str]
) -> tuple[str, ...]:
    """The close.drop points this hop carries out: those whose `when_writes` artifact is among the
    paths it wrote (`artifact_of` maps a path to its artifact name)."""
    writes = policy.writes.get(node_id)
    if writes is None:
        return ()
    made = {artifact_of[path] for path in written if path in artifact_of}
    return tuple(dict.fromkeys(rule.at for rule in writes.drops if rule.when_writes in made))
