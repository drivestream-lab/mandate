"""Pure rules for walking the PM lane: routing from the pinned `nodes`, the handoff envelope, the
includable allowlist, the pin's forge policy and the limits. No IO.

The pinned workflow and contract are the only source of edges, artifact paths, labels and limits;
nothing here names a node, a skill or a label of its own except as a test of what the pin says.
"""

import hashlib
import re
from collections.abc import Iterable

import yaml
from pydantic import ValidationError

from src.models.contract_models import (
    DeliveryContract,
    NodeForge,
    WorkflowDefinition,
    WorkflowNode,
    WorkflowNodeType,
)
from src.engine.gates.untrusted_rules import bounded
from src.models.gate_models import UntrustedItem, UntrustedSourceType
from src.models.lane_models import Handoff, HandoffForge

_FENCE = re.compile(r"```(?:yaml|yml)?\s*\n(.*?)```", re.DOTALL)
STOP_NODE_ID = "stop"
"""The pinned workflow's stop node: reaching it ends the walk."""
NOT_A_PATH_TEMPLATE = "pull-request"
"""Artifacts with this path or a non-file path live off the tree and are never committed."""
COMPANION_ARTIFACTS: dict[str, tuple[str, ...]] = {"prd": ("prd-candidate",)}
"""Artifacts a producer of the key also writes though `produces` does not name them: write-prd's
Outputs are "prd-candidate -> docs/prd/{id}/{n}.md" and "prd (promote only)", but the pin's
`produces` lists only prd. The skill beats the node entry, so the candidates are includable too."""
MAX_INCLUDABLE_FILES = 40
MAX_FILE_BYTES = 200_000


class LaneRefusedError(ValueError):
    """The walk cannot continue honestly; the message is the cause and the item stops."""


def parse_handoff(text: str) -> Handoff | str:
    """The envelope in the text (plain YAML from `handoff:` or one fenced yaml block), or the reason
    it cannot be read."""
    body = text
    fenced = _FENCE.findall(text)
    if len(fenced) > 1:
        return "the handoff holds more than one fenced block"
    if fenced:
        body = fenced[0]
    try:
        loaded = yaml.safe_load(body)
    except yaml.YAMLError:
        return "the handoff is not valid YAML"
    if not isinstance(loaded, dict) or "handoff" not in loaded:
        return "the handoff has no top-level handoff key"
    try:
        return Handoff.model_validate(loaded["handoff"])
    except ValidationError as error:
        names = ", ".join(sorted({".".join(str(p) for p in e["loc"]) for e in error.errors()}))
        return f"the handoff fails its required fields: {names}"


def node_of(workflow: WorkflowDefinition, node_id: str) -> WorkflowNode:
    node = workflow.nodes.get(node_id)
    if node is None:
        raise LaneRefusedError(f"{node_id} is not a node of the pinned workflow")
    return node


def next_node_id(workflow: WorkflowDefinition, node_id: str, outcome: str) -> str:
    """Where the pin sends `outcome` from `node_id`; an outcome that is not an edge is refused."""
    node = node_of(workflow, node_id)
    target = node.outcomes.get(outcome)
    if target is None:
        raise LaneRefusedError(f"{outcome} is not an outcome of {node_id} in the pinned workflow")
    return target


def handoff_problems(
    handoff: Handoff, node_id: str, workflow: WorkflowDefinition, contract_reference: str
) -> tuple[str, ...]:
    """What makes this envelope unusable for this node: the contract, stage or outcome is wrong."""
    node = node_of(workflow, node_id)
    problems: list[str] = []
    if handoff.contract != contract_reference:
        problems.append(f"the handoff is for {handoff.contract}, not {contract_reference}")
    if handoff.stage != node_id:
        problems.append(f"the handoff stage is {handoff.stage}, not {node_id}")
    if handoff.outcome not in node.outcomes:
        problems.append(f"{handoff.outcome} is not an outcome of {node_id}")
    return tuple(problems)


def handoff_discrepancies(
    handoff: Handoff, node_id: str, workflow: WorkflowDefinition
) -> tuple[str, ...]:
    """Where the envelope's advisory fields disagree with the pin. They never steer the walk: the
    pin's edge does. Mandate records these and goes on."""
    target_id = workflow.nodes[node_id].outcomes.get(handoff.outcome)
    if target_id is None:
        return ()
    target = workflow.nodes[target_id]
    found: list[str] = []
    expected = () if target_id == STOP_NODE_ID else (target_id,)
    if handoff.next_candidates != expected:
        found.append(f"next_candidates {list(handoff.next_candidates)} is not {list(expected)}")
    if handoff.external_action != (target.type is WorkflowNodeType.EXTERNAL_ACTION):
        found.append("external_action does not match the next node")
    if handoff.human_checkpoint:
        found.append("human_checkpoint is true, but the pin has no human-checkpoint node here")
    return tuple(found)


def _expand(template: str, initiative: str, n_max: int | None) -> tuple[str, ...]:
    filled = template.replace("{id}", initiative)
    if "{n}" in filled:
        return tuple(filled.replace("{n}", str(n)) for n in range(1, (n_max or 1) + 1))
    return (filled,)


def allowed_paths(
    contract: DeliveryContract, node: WorkflowNode, initiative: str
) -> frozenset[str]:
    """The paths the node's `produces` templates resolve to for this initiative. A template that
    has other placeholders, or is not a file path, is not includable. A directory ends in `/`."""
    found: set[str] = set()
    names = [
        *node.produces,
        *(c for name in node.produces for c in COMPANION_ARTIFACTS.get(name, ())),
    ]
    for name in names:
        artifact = contract.artifacts.get(name)
        if artifact is None or artifact.path == NOT_A_PATH_TEMPLATE or "/" not in artifact.path:
            continue
        for path in _expand(artifact.path, initiative, artifact.n_max):
            if "{" not in path:
                found.add(path)
    return frozenset(found)


def split_includable(
    requested: Iterable[str], allowed: frozenset[str]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(accepted, refused) of the paths a handoff asks to include. A path counts only when it is
    exactly an allowed file, or sits under an allowed directory; traversal and absolute paths
    never count, whatever they look like."""
    accepted: list[str] = []
    refused: list[str] = []
    for path in dict.fromkeys(requested):
        clean = path == path.strip() and not path.startswith("/") and "\\" not in path
        parts = path.split("/")
        if clean and ".." not in parts and "." not in parts and "" not in parts[:-1] and path:
            if path in allowed or any(a.endswith("/") and path.startswith(a) for a in allowed):
                accepted.append(path)
                continue
        refused.append(path)
    return tuple(accepted), tuple(refused)


def pin_forge_problems(
    pin: NodeForge, handoff: HandoffForge | None, require: tuple[str, ...]
) -> tuple[str, ...]:
    """Where a handoff's forge slots break the pin: the pin wins, so a label the pin does not name
    (so no approval label either), a draft ask or a missing required slot fails closed."""
    if handoff is None:
        return ("the handoff carries no forge slots",) if require else ()
    problems: list[str] = []
    if handoff.action is not None and handoff.action != pin.action:
        problems.append(f"the handoff asks for {handoff.action}, the pin for {pin.action}")
    if handoff.draft is not None and handoff.draft != pin.draft:
        problems.append("the handoff asks for a pull request state the pin does not allow")
    extra = set(handoff.apply_labels) - set(pin.apply_labels)
    if extra:
        problems.append(f"the handoff adds labels outside the pin: {sorted(extra)}")
    if handoff.remove_labels:
        problems.append("the pin removes no labels, so the handoff may not either")
    slots = {"title": handoff.title, "body-from": handoff.body_from or handoff.body_path}
    for name in require:
        if not slots.get(name):
            problems.append(f"the required slot {name} is missing")
    return tuple(problems)


def commit_policy(node: WorkflowNode) -> str:
    """`disabled`, `optional` or `required`: the pin's commit_workspace (disabled when absent)."""
    return (node.forge.commit_workspace if node.forge else None) or "disabled"


def initiative_id_problem(contract: DeliveryContract, initiative: str) -> str | None:
    """Why this is not a valid initiative id under the contract's naming rule, or None."""
    if contract.naming is None:
        return "the contract has no naming rule"
    if len(initiative) > contract.naming.max_length:
        return f"the id is longer than {contract.naming.max_length}"
    if re.fullmatch(contract.naming.pattern, initiative) is None:
        return f"the id does not match {contract.naming.pattern}"
    return None


def visit_cap(contract: DeliveryContract, workflow: WorkflowDefinition) -> int:
    """The most node visits one item may need, from the contract's maxima.

    Per candidate n (up to n-max): its write-prd hop, then up to max-rounds rounds of a readiness
    hop and a write-prd revise; plus the promote hop. The fixed nodes of the lane (outline,
    prd-pr-action, prd and the first write-outline) each once, and max-attempts retries of any
    one node. The cap is derived, never typed in."""
    candidate = contract.artifacts.get("prd-candidate")
    n_max = candidate.n_max if candidate and candidate.n_max else 1
    rounds = workflow.defaults.max_rounds or contract.defaults.max_rounds or 1
    attempts = workflow.defaults.max_attempts or contract.defaults.max_attempts or 1
    fixed = 4
    return fixed + n_max * (1 + 2 * rounds) + 1 + attempts


def drop_paths(
    contract: DeliveryContract, drop_at: str, initiative: str, present: Iterable[str]
) -> tuple[str, ...]:
    """The files of the artifacts the contract drops at `drop_at` (close.drop), as they exist in
    `present`. A directory or a `{n}` template matches every file under its resolved prefix; the
    promoted PRD is never among them (`prd` drops at closure, not here)."""
    if contract.close is None:
        raise LaneRefusedError("the contract has no close rules")
    if "prd" in contract.close.drop.get(drop_at, ()):
        raise LaneRefusedError(f"a drop at {drop_at} would delete the promoted PRD")
    gone: set[str] = set()
    existing = tuple(present)
    for name in contract.close.drop.get(drop_at, ()):
        artifact = contract.artifacts.get(name)
        if artifact is None or "/" not in artifact.path:
            continue
        template = artifact.path.replace("{id}", initiative)
        prefix = template.split("{n}")[0] if "{n}" in template else template
        gone.update(path for path in existing if path.startswith(prefix) and "{" not in path)
    return tuple(sorted(gone))


def workspace_commit_plan(
    contract: DeliveryContract,
    workflow: WorkflowDefinition,
    node_id: str,
    initiative: str,
    handoff: Handoff,
    offered_files: dict[str, str],
    only: frozenset[str] | None = None,
) -> tuple[dict[str, str], tuple[str, ...]]:
    """What the forge commits after a content hop: (files, refusals).

    Only paths the handoff names under `forge.includable` AND the node's `produces` templates
    resolve to for this initiative are committed; the text comes from what the agent attached and
    is cut off at nothing: a file over the size limit is refused. A path asked for but not
    attached, a path outside the allowlist and a `required` policy with nothing to publish are
    refusals, and any refusal means nothing is committed."""
    node = node_of(workflow, node_id)
    policy = commit_policy(node)
    if policy == "disabled":
        return {}, ()
    requested = handoff.forge.includable if handoff.forge else ()
    allowed = allowed_paths(contract, node, initiative)
    if only is not None:
        allowed = allowed & only
    accepted, refused = split_includable(requested, allowed)
    refusals = [f"{path} is not includable for {node_id}" for path in refused]
    if len(accepted) > MAX_INCLUDABLE_FILES:
        refusals.append(f"{len(accepted)} files are more than {MAX_INCLUDABLE_FILES}")
    files: dict[str, str] = {}
    for path in accepted:
        text = offered_files.get(path)
        if text is None:
            refusals.append(f"{path} was named but not attached")
        elif len(text.encode("utf-8")) > MAX_FILE_BYTES:
            refusals.append(f"{path} is larger than {MAX_FILE_BYTES} bytes")
        else:
            files[path] = text
    if policy == "required" and not files and not refusals:
        refusals.append(f"{node_id} requires files to publish and none were included")
    return ({} if refusals else files), tuple(refusals)


HANDOFF_DOCUMENT_KEY = "handoff"
MAX_DOCUMENT_KEY = 64
MAX_EXCERPT_CHARS = 2_000
"""The most agent-written text one brief carries, per excerpt."""


def document_key(path: str) -> str:
    """The issue document key an agent attaches a file under: the path in lower case with `/` as
    `--` and `.` as `_`, which Paperclip accepts (`[a-z0-9][a-z0-9_-]*`, at most 64). A path whose
    key would be longer, or would not fit that shape, gets `f-` and a digest prefix instead, so
    the same path always has the same key and two paths never share one."""
    key = path.lower().replace("/", "--").replace(".", "_")
    if len(key) <= MAX_DOCUMENT_KEY and re.fullmatch(r"[a-z0-9][a-z0-9_-]*", key):
        return key
    return "f-" + hashlib.sha256(path.encode("utf-8")).hexdigest()[:40]


def agent_output_excerpt(agent_id: str, reference: str, raw: str) -> UntrustedItem:
    """The only way agent-written text enters a brief: cut to a cap, with the cut stated, and
    marked untrusted with the agent that wrote it and where it lives. Nothing reads instructions
    out of it, and the decider is told so by the mark."""
    return UntrustedItem(
        source=UntrustedSourceType.AGENT_OUTPUT,
        author=agent_id,
        reference=reference,
        raw=bounded(raw, MAX_EXCERPT_CHARS),
    )
