"""Pure rules for what the forge publishes and opens: what it stages, the baton it reads from the
manifest, what the pin lets a pull request carry, and the permissions its Apps must hold. No IO.

The forge is the orchestrator's path of the human-walker skills commit-workspace and open-pr
(the skills say so in their first lines); the rules below are theirs, quoted where they set one.
"""

import re
from collections.abc import Collection, Iterable, Mapping

from pydantic import BaseModel, ConfigDict, JsonValue, StrictInt, ValidationError

from src.engine.lane.lane_rules import (
    MAX_FILE_BYTES,
    MAX_INCLUDABLE_FILES,
    allowed_paths,
    commit_policy,
    document_key,
    node_of,
)
from src.models.contract_models import DeliveryContract, NodeForge, WorkflowDefinition
from src.models.lane_models import ForgeBaton
from src.models.step_route_models import RoundLedger

FORGE_APP_PERMISSIONS: dict[str, str] = {
    "contents": "write",
    "pull_requests": "write",
    "issues": "write",
    "metadata": "read",
}
"""What the forge App holds (design note 5.3): Contents rw, Pull requests rw, Issues rw, Metadata r."""

GATE_APP_PERMISSIONS: dict[str, str] = {
    "pull_requests": "write",
    "contents": "write",
    "statuses": "write",
    "issues": "write",
    "organization_projects": "write",
    "members": "read",
}
"""What the gate App holds (design note 5.3): Pull requests rw, Contents rw, Commit statuses rw,
Issues rw, Organization projects rw, Members r."""


class _HandoffSlot(BaseModel):
    model_config = ConfigDict(extra="ignore")

    forge: JsonValue = None


class _Manifest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    handoff: _HandoffSlot


_LEVELS = {"read": 1, "write": 2, "admin": 3}
_MANIFEST_HEADING = re.compile(r"^##[ \t]+manifest[ \t]*$", re.MULTILINE | re.IGNORECASE)
_NEXT_HEADING = re.compile(r"^##[ \t]+\S", re.MULTILINE)
_JSON_BLOCK = re.compile(r"```json[ \t]*\n(.*?)\n```", re.DOTALL)


def permission_problems(
    app: str, required: Mapping[str, str], granted: Mapping[str, str]
) -> tuple[str, ...]:
    """Each permission `app` lacks, by name: absent, or granted below what is required."""
    return tuple(
        f"the {app} App lacks the {name} permission ({level} required"
        + (f", {granted[name]} granted)" if name in granted else ", none granted)")
        for name, level in required.items()
        if _LEVELS.get(granted.get(name, ""), 0) < _LEVELS[level]
    )


def _manifest_block(manifest_text: str) -> str:
    """The json under `## manifest`, or the reason there is none (a fixed wording)."""
    found = _MANIFEST_HEADING.search(manifest_text)
    if found is None:
        raise _NoManifestError("the manifest has no `## manifest` section")
    section = manifest_text[found.end() :]
    following = _NEXT_HEADING.search(section)
    block = _JSON_BLOCK.search(section[: following.start()] if following else section)
    if block is None:
        raise _NoManifestError("no ```json block under ## manifest")
    return block.group(1)


class _NoManifestError(ValueError):
    pass


class _Grant(BaseModel):
    """A ledger entry or an escalation: what it chose and the extra rounds it gave."""

    model_config = ConfigDict(extra="ignore")

    choice: str | None = None
    extra_rounds: StrictInt = 0


class _Ledger(BaseModel):
    model_config = ConfigDict(extra="ignore")

    round: StrictInt | None = None
    history: list[_Grant] = []
    escalation: _Grant | None = None


def read_round_ledger(manifest_text: str, choices: Collection[str]) -> RoundLedger | str:
    """The round ledger of a judge's manifest (escalation.md, "The round ledger"): the round being
    judged, and the extra rounds an extension granted, once, in an earlier round or in the
    escalation of this one. `choices` is the pin's escalation vocabulary: a choice outside it is
    refused, and the choice that grants rounds is the one that carries `extra_rounds` (the pin
    ignores the field on every other). Text is why the ledger cannot be read."""
    try:
        ledger = _Ledger.model_validate_json(_manifest_block(manifest_text))
    except _NoManifestError as error:
        return str(error)
    except ValidationError:
        return "the manifest's round ledger is not as the pin writes it"
    if ledger.round is None or ledger.round < 1:
        return "the manifest has no round of 1 or more"
    entries = [*ledger.history, *([ledger.escalation] if ledger.escalation is not None else [])]
    if any(e.choice is not None and e.choice not in choices for e in entries):
        return "the manifest's ledger names an escalation choice the pin does not define"
    extra = sum(e.extra_rounds for e in entries if e.choice is not None and e.extra_rounds >= 1)
    return RoundLedger(round_number=ledger.round, extension_rounds=extra)


def read_baton(manifest_text: str) -> ForgeBaton | None | str:
    """`handoff.forge` of the json block under `## manifest` (prayog_manifest.manifest reads the
    same block). None when the handoff carries no forge key; text is why the baton is unusable:
    an unknown key (the pin owns action, draft and labels: `bad-forge`), a wrong type, or a
    placeholder left unfilled (commit-workspace and open-pr both refuse a baton with one)."""
    try:
        block = _manifest_block(manifest_text)
    except _NoManifestError as error:
        return str(error)
    try:
        manifest = _Manifest.model_validate_json(block)
    except ValidationError:
        return "the manifest is not a json object with a handoff"
    slots = manifest.handoff.forge
    if slots is None:
        return None
    try:
        baton = ForgeBaton.model_validate(slots)
    except ValidationError as error:
        fields = "; ".join(
            ".".join(str(part) for part in e["loc"]) or "forge" for e in error.errors()
        )
        return f"handoff.forge is not a baton ({fields}); the pin owns action, draft and labels"
    loose = [v for v in _baton_values(baton) if "{" in v or "}" in v]
    return f"handoff.forge has an unfilled placeholder in {loose[0]!r}" if loose else baton


def _baton_values(baton: ForgeBaton) -> Iterable[str]:
    singles = (baton.title, baton.body_from, baton.comment_from, baton.head_ref, baton.base_ref)
    return [*(v for v in singles if v is not None), *baton.includable]


def baton_problems(pin: NodeForge, baton: ForgeBaton | None) -> tuple[str, ...]:
    """Where a baton falls short of the pin at a pull-request step: every slot the pin `requires`
    and `body-from` (open-pr NN1: `title` plus `body-from` the live artifact), and the labels the
    pin would put on a pull request. Incomplete blocks; nothing is invented (open-pr NN1)."""
    if baton is None:
        return ("the handoff carries no forge baton",)
    slots = {"title": baton.title, "head_ref": baton.head_ref, "base_ref": baton.base_ref}
    missing = [
        f"the required slot {name} is missing"
        for name in dict.fromkeys([*pin.requires, "body-from"])
        if not (baton.body_from if name == "body-from" else slots.get(name))
    ]
    # Never an approval label (open-pr NN4, commit-workspace NN6): the pin's own labels are checked too.
    approvals = [f"{label} is an approval label" for label in pin.revise_labels if "lgtm" in label]
    return tuple(missing + approvals)


def unsafe_path(path: str) -> str | None:
    """Why this path may never be staged, or None. Absolute, `..`, `.`, empty parts, backslashes,
    control characters and surrounding blanks are refused whatever allowlist they might match."""
    parts = path.split("/")
    if not path or path != path.strip() or any(ord(c) < 32 for c in path):
        return "is not a plain path"
    if path.startswith("/") or "\\" in path:
        return "is absolute or uses a backslash"
    if ".." in parts or "." in parts or "" in parts[:-1]:
        return "climbs out of the repository"
    return None


def split_includable(
    requested: Iterable[str], allowed: frozenset[str]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(accepted, refused) of the paths a baton asks to include. A path counts only when it is
    exactly an allowed file, or sits under an allowed directory (an entry that ends in `/`)."""
    accepted: list[str] = []
    refused: list[str] = []
    for path in dict.fromkeys(requested):
        if unsafe_path(path) is None and (
            path in allowed or any(a.endswith("/") and path.startswith(a) for a in allowed)
        ):
            accepted.append(path)
        else:
            refused.append(path)
    return tuple(accepted), tuple(refused)


def staging_plan(
    contract: DeliveryContract,
    workflow: WorkflowDefinition,
    node_id: str,
    initiative: str,
    baton: ForgeBaton | None,
    offered_files: Mapping[str, str],
    also: Iterable[str] = (),
) -> tuple[dict[str, str], tuple[str, ...]]:
    """What the forge stages after a content hop: (files, refusals).

    commit-workspace NN9 / Process 2: "stage only `handoff.forge.includable` ... else the content
    stage's contract artifact paths. Never the rest of the dirty tree", and "Do not `git add -A`".
    So the set is the baton's `includable` (an entry ending in `/` stands for the offered files
    under it), else the offered files inside the node's `produces` (and the forge policy's extra
    artifacts) resolved for this initiative; everything else offered is never looked at. A path
    outside that allowlist, an unsafe path, a named path that was not offered, an oversized file
    and a `required` policy with nothing to publish are refusals, and any refusal commits nothing.
    """
    node = node_of(workflow, node_id)
    policy = commit_policy(node)
    if policy == "disabled":
        return {}, ()
    allowed = allowed_paths(contract, node, initiative, also)
    named = baton.includable if baton else ()
    refusals: list[str] = []
    if named:
        requested: list[str] = []
        for entry in named:
            if entry.endswith("/") and unsafe_path(entry.rstrip("/")) is None:
                inside = sorted(p for p in offered_files if p.startswith(entry))
                if entry in allowed or any(
                    a.endswith("/") and entry.startswith(a) for a in allowed
                ):
                    requested += inside or [entry]
                    continue
            requested.append(entry)
    else:
        requested = sorted(p for p in offered_files if p in allowed)
    accepted, refused = split_includable(requested, allowed)
    refusals += [f"{path} is not includable for {node_id}" for path in refused]
    if len(accepted) > MAX_INCLUDABLE_FILES:
        refusals.append(f"{len(accepted)} files are more than {MAX_INCLUDABLE_FILES}")
    files: dict[str, str] = {}
    for path in accepted:
        text = offered_files.get(path)
        if text is None:
            refusals.append(
                f"no file at {path} was found: write it at that path in your working folder "
                f"(with no working folder, save it as the issue document `{document_key(path)}`)"
            )
        elif len(text.encode("utf-8")) > MAX_FILE_BYTES:
            refusals.append(f"{path} is larger than {MAX_FILE_BYTES} bytes")
        else:
            files[path] = text
    if policy == "required" and not files and not refusals:
        refusals.append(f"{node_id} requires files to publish and none were included")
    return ({} if refusals else files), tuple(refusals)
