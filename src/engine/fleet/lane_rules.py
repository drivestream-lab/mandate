"""Pure rules that read the pinned workflow: the lane a profile starts, and the pin cross-checks.

The lane is the graph of the kind whose first block is the profile's entrypoint, from that
entrypoint up to and including the first gate that merges. Nothing here names a role, skill, gate
or kind: the contract and the workflow say them. No IO.
"""

import re

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from src.models.contract_models import DeliveryContract, GraphBlock, WorkflowDefinition
from src.models.fleet_models import (
    FleetRefusalType,
    FleetRefusedError,
    Lane,
    LaneEntry,
    StanceSources,
)

_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_SKILL_BLOCKS = frozenset({"step", "review"})


class HarnessProfile(BaseModel):
    """profiles/<name>.yaml of the pinned skills release: what the profile's agents need."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    profile: str


class SkillsPin(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    repo: str
    ref: str
    profile: str
    skills: tuple[str, ...]


class HarnessPin(BaseModel):
    """The meta repo's .harness-pin.yaml: the contract and the skills release it pins."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    delivery_contract: str
    agent_skills: SkillsPin


def read_harness_pin(text: str) -> HarnessPin:
    try:
        return HarnessPin.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise FleetRefusedError(
            FleetRefusalType.INPUTS_UNREADABLE, "the harness pin does not load"
        ) from error


def read_profile(text: str) -> HarnessProfile:
    try:
        return HarnessProfile.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise FleetRefusedError(
            FleetRefusalType.INPUTS_UNREADABLE, "the harness profile does not load"
        ) from error


def check_pin(pin_ref: str, submodule_commit: str, tag_tip: str | None) -> None:
    """The pin's ref must be the submodule's commit, or an immutable tag whose tip is that commit.

    `tag_tip` is the commit the ref resolves to now, or None when it was not resolved. A ref that
    is a commit is compared directly; a tag that resolves anywhere else is refused.
    """
    if _COMMIT.fullmatch(submodule_commit) is None:
        raise FleetRefusedError(
            FleetRefusalType.PIN_MISMATCH, "the prayog-skills submodule is not at a commit"
        )
    if _COMMIT.fullmatch(pin_ref) is not None:
        if pin_ref != submodule_commit:
            raise FleetRefusedError(
                FleetRefusalType.PIN_MISMATCH,
                f"the pin names {pin_ref}, the submodule is at {submodule_commit}",
            )
        return
    if tag_tip != submodule_commit:
        shown = "nothing" if tag_tip is None else tag_tip
        raise FleetRefusedError(
            FleetRefusalType.PIN_MISMATCH,
            f"the pin tag {pin_ref} resolves to {shown}, the submodule is at {submodule_commit}",
        )


def derive_lane(
    contract: DeliveryContract,
    workflow: WorkflowDefinition,
    profile: str,
    kind: str | None = None,
) -> Lane:
    """The lane a profile works: the stretch of a kind's graph from the profile's entrypoint up to
    and including the next blocking merge gate. Without `kind`, the one kind whose graph starts at
    the entrypoint (a lane that starts work); with it, that kind's graph, wherever the entrypoint
    sits in it (a later lane, such as the spec lane after the PRD gate)."""
    entry = workflow.entrypoints.get(profile)
    if entry is None:
        raise FleetRefusedError(
            FleetRefusalType.INPUTS_UNREADABLE, f"the workflow has no entrypoint for {profile}"
        )
    candidates = [
        (name, sequence, index)
        for name, graph in sorted(workflow.kinds.items())
        if kind is None or name == kind
        for sequence in _sequences(graph.graph)
        for index, block in enumerate(sequence)
        if block.skill == entry
        and block.block in _SKILL_BLOCKS
        and (kind is not None or (index == 0 and sequence is graph.graph))
    ]
    if len(candidates) != 1:
        where = f"the graph of {kind}" if kind else "a kind's first block"
        raise FleetRefusedError(
            FleetRefusalType.INPUTS_UNREADABLE,
            f"{len(candidates)} places in {where} start at {entry}; the lane needs exactly one",
        )
    kind_name, graph, start = candidates[0]
    kind = kind_name
    by_name = {_name(block): block for block in graph}
    entries: list[LaneEntry] = []
    current = graph[start]
    seen: set[str] = set()
    while True:
        name = _name(current)
        if name in seen:
            raise FleetRefusedError(FleetRefusalType.INPUTS_UNREADABLE, f"{kind} loops at {name}")
        seen.add(name)
        entries.append(_entry(current))
        if current.block == "gate" and current.merge is not None and current.blocking:
            break
        if current.next is None or current.next not in by_name:
            raise FleetRefusedError(
                FleetRefusalType.INPUTS_UNREADABLE,
                f"the lane of {kind} ends at {name} before any merge gate",
            )
        current = by_name[current.next]
    known = {*contract.roles.core, *contract.roles.deciders, *contract.roles.optional}
    for lane_entry in entries:
        if lane_entry.role not in known:
            raise FleetRefusedError(
                FleetRefusalType.UNKNOWN_ROLE,
                f"{lane_entry.role} is on the lane of {kind} but is not a role of the contract",
            )
    return Lane(kind=kind, entries=tuple(entries))


def stance_sources(contract: DeliveryContract, workflow: WorkflowDefinition) -> StanceSources:
    """The roles the contract gives each stance: the personas of the lanes (builders), the roles
    that run a lane's judge skill (judges), the owners of decision kinds and the deciders of merge
    gates."""
    runs = skill_roles(workflow)
    return StanceSources(
        builders=frozenset(role for lane in contract.lanes.values() for role in lane.personas),
        judges=frozenset(
            role
            for lane in contract.lanes.values()
            if lane.judge is not None
            for role in runs.get(lane.judge, frozenset())
        ),
        owners=frozenset(kind.owner for kind in contract.decision_kinds.values()),
        deciders=frozenset(gate.decider for gate in contract.merge_gates.values()),
    )


def skill_roles(workflow: WorkflowDefinition) -> dict[str, frozenset[str]]:
    """Each skill of the workflow and the roles that run it: the role of a step or review block,
    the decider of a gate that runs the skill, in every kind's graph and every nested body."""
    found: dict[str, set[str]] = {}
    for _, kind in sorted(workflow.kinds.items()):
        for sequence in _sequences(kind.graph):
            for block in sequence:
                if block.skill is None:
                    continue
                role = block.decider if block.block == "gate" else block.role
                if role is not None:
                    found.setdefault(block.skill, set()).add(role)
    return {skill: frozenset(roles) for skill, roles in found.items()}


def _sequences(
    blocks: tuple[GraphBlock, ...],
) -> list[tuple[GraphBlock, ...]]:
    """The graph and every nested body (a `parallel` or `loop` block's), each a sequence the
    blocks' `next` links within."""
    found = [blocks]
    for block in blocks:
        if block.body:
            found.extend(_sequences(block.body))
    return found


def _name(block: GraphBlock) -> str:
    return block.id or block.skill or block.block


def _entry(block: GraphBlock) -> LaneEntry:
    if block.block in _SKILL_BLOCKS and block.role is not None and block.skill is not None:
        return LaneEntry(role=block.role, skill=block.skill)
    if block.block == "gate" and block.decider is not None:
        return LaneEntry(
            role=block.decider, skill=block.skill, gate=block.id, gate_class=block.gate_class
        )
    raise FleetRefusedError(
        FleetRefusalType.INPUTS_UNREADABLE,
        f"{_name(block)} on the lane has no role or decider",
    )
