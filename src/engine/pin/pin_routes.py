"""What the pin says happens next: outcomes, lanes, forge policy and paths, authorisation.

Pure functions over an accepted Pin. Mandate keeps no table of its own for any of this (ER-14);
a node, outcome or lane the pin does not define is refused, never defaulted.
"""

import re
from collections import deque

from src.models.pin_models import (
    ArtifactPath,
    GraphBlock,
    LaneRoute,
    Pin,
    StepForgePolicy,
    WorkflowNode,
)

_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


class PinRouteError(ValueError):
    """The pin does not define what was asked of it."""


def node(pin: Pin, node_id: str) -> WorkflowNode:
    found = pin.workflow.nodes.get(node_id)
    if found is None:
        raise PinRouteError(f"the pin has no node {node_id}")
    return found


def next_node(pin: Pin, node_id: str, outcome: str) -> str:
    """The node the pin names for this node's outcome."""
    target = node(pin, node_id).outcomes.get(outcome)
    if target is None:
        raise PinRouteError(f"node {node_id} has no outcome {outcome}")
    return target


def handoff_artifact(pin: Pin, node_id: str, outcome: str) -> str:
    """The artifact whose manifest carries this node's handoff for this outcome."""
    source = node(pin, node_id).handoff_from
    if isinstance(source, dict):
        artifact = source.get(outcome)
        if artifact is None:
            raise PinRouteError(f"node {node_id} names no handoff artifact for {outcome}")
        return artifact
    if source is None:
        raise PinRouteError(f"node {node_id} has no handoff artifact")
    return source


def artifact_path(pin: Pin, artifact: str, initiative: str) -> ArtifactPath:
    """The artifact's path for an initiative: the contract's template with the id filled in."""
    definition = pin.contract.artifacts.get(artifact)
    if definition is None:
        raise PinRouteError(f"the contract has no artifact {artifact}")
    return ArtifactPath(artifact=artifact, path=definition.path.replace("{id}", initiative))


def path_matches(template: ArtifactPath, path: str) -> bool:
    """True when path is the artifact's path, any placeholder left standing for one plain path
    part, or (for a directory artifact, ending in /) a file under it."""
    pattern = "".join(
        "[^/]+" if index % 2 else re.escape(part)
        for index, part in enumerate(_PLACEHOLDER.split(template.path))
    )
    if template.path.endswith("/"):
        return re.fullmatch(pattern + r".+", path) is not None and ".." not in path.split("/")
    return re.fullmatch(pattern, path) is not None


def step_forge_policy(pin: Pin, node_id: str, initiative: str) -> StepForgePolicy:
    """The forge policy of a step, with the paths of what it produces, from the pin only."""
    step = node(pin, node_id)
    forge = step.forge
    return StepForgePolicy(
        node=node_id,
        commit_workspace=forge.commit_workspace if forge else None,
        action=forge.action if forge else None,
        draft=forge.draft if forge else None,
        requires=forge.requires if forge else (),
        revise_labels=forge.revise_labels if forge else (),
        authorization=step.authorization,
        paths=tuple(artifact_path(pin, artifact, initiative) for artifact in step.produces),
    )


def lane_start(pin: Pin, kind: str, lane: str) -> str:
    """The first node of the lane in the kind's graph."""
    definition = pin.workflow.kinds.get(kind)
    if definition is None:
        raise PinRouteError(f"the pin has no kind {kind}")
    for skill in _graph_skills(definition.graph):
        found = pin.workflow.nodes.get(skill)
        if found is not None and found.lane == lane:
            return skill
    raise PinRouteError(f"kind {kind} has no step in lane {lane}")


def lane_route(pin: Pin, kind: str, lane: str) -> LaneRoute:
    """The lane's nodes reached from its start through any outcome, in the order first reached,
    and the nodes outside the lane its outcomes lead to. A gate or external action with no lane
    belongs to the lane that reaches it."""
    if lane not in pin.contract.lanes:
        raise PinRouteError(f"the contract has no lane {lane}")
    start = lane_start(pin, kind, lane)
    nodes: list[str] = []
    exits: list[str] = []
    queue = deque([start])
    while queue:
        current = queue.popleft()
        if current in nodes or current in exits:
            continue
        found = node(pin, current)
        if found.lane not in (None, lane) or not found.outcomes:
            exits.append(current)
            continue
        nodes.append(current)
        queue.extend(found.outcomes.values())
    return LaneRoute(lane=lane, start=start, nodes=tuple(nodes), exits=tuple(exits))


def _graph_skills(blocks: tuple[GraphBlock, ...]) -> list[str]:
    skills: list[str] = []
    for block in blocks:
        if block.skill is not None:
            skills.append(block.skill)
        skills.extend(_graph_skills(block.body))
    return skills
