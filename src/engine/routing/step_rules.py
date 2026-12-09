"""Who works a step and what it is told (RTE-01, RTE-02, ER-14). Pure.

Everything comes from the pin and the hiring manifest, which start-up has checked against each
other: the persona that works a skill node holds that skill; the owner of a lane is the persona
with the owner stance among the lane's contract roles; a gate's decider is the persona hired for
the gate's decider role; an external action's authoriser is the lane's owner. Nothing is guessed:
a node the pin and the manifest do not settle is refused.
"""

from src.engine.pin.pin_routes import PinRouteError, node
from src.models.desk_models import DeskChanges
from src.models.hiring_models import HiringManifest, StanceType
from src.models.initiative_models import DeliverableKindType
from src.models.pin_models import Pin, WorkflowNodeType

INTAKE_ENTRYPOINT = "meta-pm"
"""A brief enters the pin at the meta repo's product lane (workflow.yaml `entrypoints`)."""


def entry_node(pin: Pin, entrypoint: str = INTAKE_ENTRYPOINT) -> str:
    found = pin.workflow.entrypoints.get(entrypoint)
    if found is None:
        raise PinRouteError(f"the pin has no entrypoint {entrypoint}")
    return found


def node_lane(pin: Pin, node_id: str) -> str:
    lane = node(pin, node_id).lane
    if lane is None:
        raise PinRouteError(f"node {node_id} belongs to no lane")
    return lane


def lane_owner(pin: Pin, manifest: HiringManifest, lane: str) -> str:
    """The persona that owns the lane: the owner stance among the lane's contract roles."""
    definition = pin.contract.lanes.get(lane)
    if definition is None:
        raise PinRouteError(f"the contract has no lane {lane}")
    owners = sorted(
        name
        for name, persona in manifest.personas.items()
        if persona.stance is StanceType.OWNER and persona.contract_role in definition.personas
    )
    if len(owners) != 1:
        raise PinRouteError(f"lane {lane} has {len(owners)} owner personas, not one: {owners}")
    return owners[0]


def watcher(manifest: HiringManifest) -> str:
    """The persona that watches steps at rest (the coordinator, C7)."""
    found = sorted(
        name
        for name, persona in manifest.personas.items()
        if persona.stance is StanceType.COORDINATOR
    )
    if len(found) != 1:
        raise PinRouteError(f"the manifest has {len(found)} coordinators, not one")
    return found[0]


def step_persona(pin: Pin, manifest: HiringManifest, node_id: str, lane: str) -> str:
    """The persona that works this node in this lane."""
    step = node(pin, node_id)
    if step.type is WorkflowNodeType.SKILL:
        holders = sorted(n for n, p in manifest.personas.items() if node_id in p.skills)
        if len(holders) != 1:
            raise PinRouteError(f"skill {node_id} is held by {holders}, not by one persona")
        persona = manifest.personas[holders[0]]
        lane_roles = pin.contract.lanes[lane].personas if lane in pin.contract.lanes else ()
        if persona.contract_role not in lane_roles:
            raise PinRouteError(f"{holders[0]} is not one of lane {lane}'s roles {lane_roles}")
        return holders[0]
    if step.type is WorkflowNodeType.EXTERNAL_ACTION:
        return lane_owner(pin, manifest, lane)
    if step.type is WorkflowNodeType.GATE:
        deciders = sorted(
            n for n, p in manifest.personas.items() if p.contract_role == step.decider
        )
        if len(deciders) != 1:
            raise PinRouteError(f"gate {node_id}'s decider {step.decider} is {deciders}")
        return deciders[0]
    raise PinRouteError(f"node {node_id} is a {step.type}; nobody works it")


def deliverable_kind(pin: Pin, node_id: str) -> DeliverableKindType:
    """A skill that produces artifacts delivers a file; a decision node a decision comment."""
    step = node(pin, node_id)
    if step.type is WorkflowNodeType.SKILL:
        return DeliverableKindType.FILE if step.produces else DeliverableKindType.NONE
    if step.type in (WorkflowNodeType.GATE, WorkflowNodeType.EXTERNAL_ACTION):
        return DeliverableKindType.DECISION_COMMENT
    return DeliverableKindType.NONE


def step_body(
    initiative: str,
    node_id: str,
    round_number: int,
    desk: str,
    branch: str,
    root_identifier: str,
    deliverable: DeliverableKindType,
    note: str | None,
) -> str:
    """The brief of a skill step: what to run, where, how to check and how to hand off."""
    kinds = {
        DeliverableKindType.FILE: "the artifact your skill writes, on the desk",
        DeliverableKindType.DECISION_COMMENT: "your decision and its reason, as a comment here",
        DeliverableKindType.NONE: "nothing beyond the handoff",
    }
    lines = [
        f"Initiative: **{initiative}**. Step: **{node_id}**, round {round_number}.",
        "",
        f"Run your `{node_id}` skill for this step. The brief is on {root_identifier}.",
        "",
        f"- Desk: `{desk}`, on branch `{branch}`, checked out for you; the pin is "
        "`prayog-skills/` there. Write your files there, in place. Never run git.",
        f"- Check, from the desk: `python3 prayog-skills/scripts/check.py {node_id} {initiative}`.",
        f"- Deliverable: {kinds[deliverable]}.",
        f"- When check.py prints PASS, call Mandate's `handoff` tool with initiative "
        f"`{initiative}`, step `{node_id}` and the handoff path check.py printed. On `accepted`, "
        "Mandate commits your files with its forge App, closes this issue and opens the next "
        "step: end your turn then, without finishing this issue yourself. On `refused`, fix "
        "every finding and hand off again.",
        "- A question or a confirmation for an owner goes through Mandate's `ask` tool from this "
        "issue; then block this issue on every question you asked and end the turn.",
    ]
    if note:
        lines.extend(["", "## Note from Mandate", "", note])
    return "\n".join(lines)


def decision_owner(pin: Pin, manifest: HiringManifest, kind: str) -> str:
    """The persona that owns a decision kind: the owner stance hired for the kind's owner role."""
    decision = pin.contract.decision_kinds.get(kind)
    if decision is None:
        raise PinRouteError(f"the contract has no decision kind {kind}")
    owners = sorted(
        name
        for name, persona in manifest.personas.items()
        if persona.stance is StanceType.OWNER and persona.contract_role == decision.owner
    )
    if len(owners) != 1:
        raise PinRouteError(f"decision kind {kind} has {len(owners)} owner personas: {owners}")
    return owners[0]


def authorise_body(
    initiative: str,
    node_id: str,
    round_number: int,
    branch: str,
    root_identifier: str,
    note: str | None,
) -> str:
    """The brief of an external action the pin's authoriser authorises (`authorization:
    explicit`): what Mandate will do, and how to authorise or hold it."""
    lines = [
        f"Initiative: **{initiative}**. Step: **{node_id}**, round {round_number}.",
        "",
        f"Mandate is ready to open the pull request of branch `{branch}` with its forge App. The "
        f"brief is on {root_identifier}; the artifacts are on the branch. You are the pin's "
        "authoriser for this action: it runs only on your decision.",
        "",
        f"- Read what the pull request would carry (the artifacts on `{branch}` and the steps "
        "under this lane), then call Mandate's `authorise` tool with initiative "
        f"`{initiative}`, step `{node_id}`, decision `authorise` or `hold`, and your reason.",
        "- On `authorised`, Mandate opens the pull request and closes this issue: end your turn. "
        "On `held`, say in a comment what must change; Mandate holds the lane.",
        "- Never open a pull request or run git yourself.",
    ]
    if note:
        lines.extend(["", "## Note from Mandate", "", note])
    return "\n".join(lines)


def stale_desk(changes: DeskChanges) -> str | None:
    """Why a desk may not be woken on (RTE-05): changes no step handed off, or None."""
    left = [*changes.written, *(f"{path} (deleted)" for path in changes.deleted)]
    if not left:
        return None
    return f"the desk has changes no step handed off: {', '.join(left[:10])}"
