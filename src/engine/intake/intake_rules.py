"""Intake (INT-01, INT-02): the initiative's id from its brief, the titles of the issues Mandate
creates, and the lane facts block (ADR-006). Pure.

The id is derived from the brief, so the same brief sent twice names the same initiative, and one
workflow per initiative id makes it one initiative. A title is the idempotency key of an issue
Mandate creates under a parent: before creating, Mandate looks for a child with the same title.
"""

import hashlib
import re

from src.models.initiative_models import LaneFacts
from src.models.paperclip_models import Issue, IssueStatusType

_WHITESPACE = re.compile(r"\s+")
_ITEM_ID = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+$")
_ID_DIGITS = 6
_FACTS_START = "<!-- mandate:lane-facts -->"
_FACTS_END = "<!-- /mandate:lane-facts -->"
_FACT_LINE = re.compile(r"^- ([a-z ]+): (.*)$")


class IntakeRefusedError(ValueError):
    """The brief or the id cannot make an initiative; the message is the cause."""


def brief_digest(brief: str) -> str:
    """The brief's sha256 over its words, so spacing and line breaks do not make a new brief."""
    return hashlib.sha256(_WHITESPACE.sub(" ", brief).strip().encode("utf-8")).hexdigest()


def initiative_id(prefix: str, brief: str) -> str:
    """The initiative's id: the programme's prefix and the brief's digest, by the pin's item id
    pattern (`<letters>-<part>-...`)."""
    if not brief.strip():
        raise IntakeRefusedError("the brief is empty")
    candidate = f"{prefix}-{brief_digest(brief)[:_ID_DIGITS].upper()}"
    if not _ITEM_ID.fullmatch(candidate) or len(candidate) > 64:
        raise IntakeRefusedError(f"{candidate} is not an item id the pin accepts")
    return candidate


def root_title(initiative: str, title: str) -> str:
    return f"{initiative}: {title.strip()}"


def lane_title(lane: str, initiative: str) -> str:
    return f"{lane}-lane: {initiative}"


def step_title(node: str, initiative: str, round_number: int) -> str:
    return f"{node}: {initiative}, round {round_number}"


def root_description(initiative: str, title: str, brief: str, operator: str) -> str:
    return "\n".join(
        [
            f"Initiative **{initiative}**: {title.strip()}",
            "",
            f"Opened by Mandate from {operator}'s brief. Mandate creates and closes this issue, its "
            "lanes and its steps; the work happens in the step issues under each lane.",
            "",
            "## Brief",
            "",
            brief.strip(),
        ]
    )


def lane_description(facts: LaneFacts) -> str:
    """The lane issue's description: what the lane is, and its facts block."""
    return "\n".join(
        [
            f"The **{facts.lane}** lane of {facts.initiative}, owned by the {facts.owner}. Mandate "
            "opens each step of the lane under this issue and rewrites the facts below on every "
            "move. Nobody is assigned here; the work is in the step issues.",
            "",
            lane_facts_block(facts),
        ]
    )


def lane_facts_block(facts: LaneFacts) -> str:
    rows = {
        "initiative": facts.initiative,
        "lane": facts.lane,
        "owner": facts.owner,
        "root issue": facts.root_issue_id,
        "desk": facts.desk,
        "branch": facts.branch,
        "current step": facts.current_step or "none",
        "pull request": facts.pull_request or "none",
        "held at": facts.held_at or "nothing",
        "closed": "yes" if facts.closed else "no",
    }
    lines = [f"- {name}: {value}" for name, value in rows.items()]
    return "\n".join([_FACTS_START, "## Lane facts (written by Mandate)", *lines, _FACTS_END])


def read_lane_facts(description: str | None) -> dict[str, str]:
    """The facts block of a lane issue's description, or nothing when it has none."""
    if not description or _FACTS_START not in description or _FACTS_END not in description:
        return {}
    block = description.split(_FACTS_START, 1)[1].split(_FACTS_END, 1)[0]
    facts: dict[str, str] = {}
    for line in block.splitlines():
        found = _FACT_LINE.match(line.strip())
        if found is not None:
            facts[found.group(1)] = found.group(2).strip()
    return facts


def left_open(issues: list[Issue]) -> list[Issue]:
    """The issues of a stopped tree that are still open: a stop leaves none (OPS-03)."""
    return [i for i in issues if i.status not in (IssueStatusType.DONE, IssueStatusType.CANCELLED)]
