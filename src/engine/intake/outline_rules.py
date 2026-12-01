"""Pure rules for outline intake. No IO, no clock.

The outline standard is the list the pinned sign-gate skill gives under "Document standard at the
gate"; if that section cannot be read the outline is not checked and nothing starts. An outline
is judged by typed facts only: each required section must be a heading with some text under it.
The initiative id is a pure function of the programme and the outline's content digest, and must
fit the contract's id convention. Mandate never judges whether an outline is good.
"""

import hashlib
import re
from collections.abc import Collection

from src.models.contract_models import Naming, WorkflowDefinition
from src.models.gate_models import BriefOption, GateBrief, GateClassType
from src.models.ledger_models import EvidenceReference

STANDARD_HEADING = "Document standard at the gate"
STANDARD_DOCUMENT = "outline"
STANDARD_PATH = "skills/sign-gate/SKILL.md"
INITIATIVE_KIND = "initiative"
ACCEPT_OPTION = "accept"
DECLINE_OPTION = "decline"
OUTLINE_EVIDENCE = "outline"

_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_SECTION_NAME = re.compile(r"^[a-z][a-z0-9-]*$")


class OutlineRulesError(ValueError):
    """The standard, the id convention or the workflow cannot be read; the message says why."""


def section_name(heading: str) -> str:
    """A heading as a section name: lowercase, runs of other characters become one hyphen."""
    return re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")


def parse_outline_standard(skill_text: str) -> tuple[str, ...]:
    """The sections the pinned skill requires of an outline, or OutlineRulesError."""
    lines = skill_text.splitlines()
    start = next(
        (
            i
            for i, line in enumerate(lines)
            if STANDARD_HEADING in line and line.lstrip("# ") != line
        ),
        None,
    )
    if start is None:
        raise OutlineRulesError(f"the pinned skill has no section '{STANDARD_HEADING}'")
    entry: list[str] = []
    for line in lines[start + 1 :]:
        if _HEADING.match(line):
            break
        if line.startswith("- "):
            if entry:
                break
            if line[2:].startswith(f"{STANDARD_DOCUMENT}:"):
                entry.append(line[2 + len(STANDARD_DOCUMENT) + 1 :])
        elif entry and line.strip():
            entry.append(line)
        elif entry:
            break
    names = tuple(section_name(part) for part in " ".join(entry).split(",") if part.strip())
    if not names or any(not _SECTION_NAME.match(name) for name in names):
        raise OutlineRulesError(f"the pinned skill's {STANDARD_DOCUMENT} standard is unreadable")
    if len(set(names)) != len(names):
        raise OutlineRulesError(
            f"the pinned skill's {STANDARD_DOCUMENT} standard repeats a section"
        )
    return names


def outline_gaps(text: str, required: Collection[str]) -> tuple[str, ...]:
    """The required sections that are not a heading with text under it, in the standard's order."""
    present: set[str] = set()
    name: str | None = None
    body: list[str] = []
    for line in [*text.splitlines(), "# "]:
        heading = _HEADING.match(line)
        if heading is None:
            body.append(line)
            continue
        if name is not None and any(part.strip() for part in body):
            present.add(name)
        name, body = section_name(heading.group(1)), []
    return tuple(section for section in required if section not in present)


def outline_digest(text: str) -> str:
    """The digest of the outline's content: line endings and trailing space do not change it."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return hashlib.sha256("\n".join(lines).strip().encode("utf-8")).hexdigest()


def initiative_id(programme_slug: str, digest: str, naming: Naming | None) -> str:
    """The initiative's id from the programme and the outline digest; it must fit the contract's
    id convention or nothing is created."""
    if naming is None:
        raise OutlineRulesError("the pinned contract has no id convention (naming)")
    short = hashlib.sha256(f"{programme_slug}\n{digest}".encode()).hexdigest()[:10]
    chosen = f"init-{short}"
    if len(chosen) > naming.max_length or re.fullmatch(naming.pattern, chosen) is None:
        raise OutlineRulesError(f"{chosen} does not fit the contract's id convention")
    return chosen


def initiative_entrypoint(workflow: WorkflowDefinition) -> str:
    """The entrypoint whose node is the first skill step of the initiative kind's graph."""
    kind = workflow.kinds.get(INITIATIVE_KIND)
    first = next((b.skill for b in kind.graph if b.skill), None) if kind else None
    if first is None:
        raise OutlineRulesError(f"the workflow has no first step for kind {INITIATIVE_KIND}")
    names = sorted(name for name, node in workflow.entrypoints.items() if node == first)
    if len(names) != 1:
        raise OutlineRulesError(f"{len(names)} entrypoints start at {first}; exactly one must")
    return names[0]


def walking_skeleton_refusal(
    workflow: WorkflowDefinition, created: tuple[str, ...], released: bool
) -> str | None:
    """Why this initiative may not start now, or None. The first initiative of a programme is the
    walking skeleton; no other starts until that one is released. A workflow that does not name
    the rule stops the work."""
    kind = workflow.kinds.get(INITIATIVE_KIND)
    if kind is None or not kind.first_of_programme:
        raise OutlineRulesError(
            f"the workflow does not say what a programme's first {INITIATIVE_KIND} is"
        )
    if created and not released:
        return (
            f"{created[0]} is this programme's {kind.first_of_programme} and is not released; "
            "no other initiative starts before it is"
        )
    return None


def outline_brief(
    initiative: str, digest: str, text: str, standard: tuple[str, ...], meta_commit: str
) -> GateBrief:
    """The intent decision put to the decision owner: accept the outline and start the initiative."""
    return GateBrief(
        gate_class=GateClassType.INTENT,
        title=f"Accept outline for {initiative}",
        what_is_decided=(
            f"Whether this outline starts initiative {initiative} (outline digest {digest}).\n\n"
            f"{text}"
        ),
        options=(
            BriefOption(
                option_id=ACCEPT_OPTION,
                description="Accept the outline",
                impact=f"{initiative} is created and its first step starts",
            ),
            BriefOption(
                option_id=DECLINE_OPTION,
                description="Do not accept the outline",
                impact="Nothing starts; a changed outline can be submitted",
            ),
        ),
        recommendation=ACCEPT_OPTION,
        recommendation_reason=f"it has every section the standard requires: {', '.join(standard)}",
        head_sha=meta_commit,
        evidence=(EvidenceReference(kind=OUTLINE_EVIDENCE, reference=initiative, digest=digest),),
        after_signoff="The decision is recorded; acceptance creates the initiative and starts it",
    )
