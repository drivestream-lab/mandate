"""Pure rules for the decision flow: which options a decision point offers, the hard checks run
on a call, the human-intervention reading and the idempotency keys.

Mandate never judges (ER-04): these are typed comparisons over facts Mandate computed. An option
that would break a hard rule is never offered, and the post-call check refuses it again as a
second guard.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from src.models.gate_models import BriefOption
from src.models.lane_models import DecisionPointType, LaneFacts
from src.models.role_output_models import CallStamp

ESCALATE = "escalate"
PROCEED = "proceed"
HUMAN_AUTHOR_TYPE = "user"
"""Paperclip's `authorType` for a comment a person wrote through a board session or key."""


class RefusalType(StrEnum):
    """Why Mandate refused to act on a call; each one stops the item for a human."""

    NOT_OFFERED = "call-not-offered"
    ON_EXHAUSTED = "on-exhausted"
    VISIT_CAP = "visit-cap-reached"
    DECIDER_UNSURE = "decider-unsure"
    CALL_INVALID = "call-invalid"


class CommentFact(BaseModel):
    """What the human reading needs of one issue comment, and nothing of its text."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    comment_id: str
    author_type: str | None
    author_agent_id: str | None
    created_at: datetime | None = None


def _option(option_id: str, description: str, impact: str) -> BriefOption:
    return BriefOption(option_id=option_id, description=description, impact=impact)


def offered_options(
    point: DecisionPointType, facts: LaneFacts, outcomes: Mapping[str, str] | None = None
) -> tuple[BriefOption, ...]:
    """The options Mandate puts to the decider at this point, from the pin and typed facts only.

    A start or an action is proceed or escalate. A gate offers its own outcomes from the pinned
    workflow, each with the node it leads to, and escalate. Past the visit cap only escalate is
    offered. Nothing here names an outcome, a node or an artifact."""
    escalate = _option(ESCALATE, "Stop and hand this to a person", "The item waits for a human")
    if facts.visits >= facts.visit_cap:
        return (escalate,)
    if point is DecisionPointType.GATE:
        return (
            *(
                _option(outcome, f"Record {outcome}", f"The walk goes to {target}")
                for outcome, target in (outcomes or {}).items()
            ),
            escalate,
        )
    return (_option(PROCEED, f"Proceed with {facts.node}", "Mandate carries it out"), escalate)


def call_refusal(
    point: DecisionPointType,
    option: str,
    facts: LaneFacts,
    offered: Sequence[BriefOption],
) -> RefusalType | None:
    """The second guard, run after the call: why Mandate refuses to act on `option`, or None.

    An escalate is not refused: it is a call, and it stops the item (`decider-unsure`)."""
    del point
    if option == ESCALATE:
        return RefusalType.DECIDER_UNSURE
    if option not in {item.option_id for item in offered}:
        return RefusalType.NOT_OFFERED
    if facts.visits >= facts.visit_cap:
        return RefusalType.VISIT_CAP
    return None


def human_intervened(comments: Sequence[CommentFact], notice_comment_id: str) -> bool:
    """True when a person commented after the notice. A person is `authorType: user` with no agent
    behind it; an agent's or the system's comment never counts. Order is by time, then by the
    order Paperclip listed them. Fails closed: when the notice is not in the list the window cannot
    be read, so this answers True (a person is treated as having stepped in)."""
    if notice_comment_id not in {comment.comment_id for comment in comments}:
        return True
    ordered = sorted(
        enumerate(comments),
        key=lambda pair: (pair[1].created_at is None, pair[1].created_at, pair[0]),
    )
    seen_notice = False
    for _, comment in ordered:
        if comment.comment_id == notice_comment_id:
            seen_notice = True
            continue
        if (
            seen_notice
            and comment.author_agent_id is None
            and (comment.author_type == HUMAN_AUTHOR_TYPE)
        ):
            return True
    return False


def held(labels: Sequence[str], status_blocked: bool, hold_label: str) -> bool:
    """True when the item carries the contract's hold label or Paperclip's blocked status."""
    return hold_label in labels or status_blocked


def decision_key(node: str, visit: int, ask: int) -> str:
    """The idempotency key of one ask: `decision:{node}:{visit}:{ask}`."""
    return f"decision:{node}:{visit}:{ask}"


class AllowedStamp(BaseModel):
    """The values a gate call's stamp may carry: Mandate copies the stamp into the attestation and
    never fills it in, so anything else signs nothing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: str
    skill: str
    skill_version: str
    profile: str
    kind: str
    models: tuple[str, ...]


def stamp_problem(stamp: CallStamp | None, allowed: AllowedStamp) -> str | None:
    """Why the stamp on a gate call is not an allowed one, or None."""
    if stamp is None:
        return "the call carries no stamp"
    wrong = [
        name
        for name, got, want in (
            ("role", stamp.role, allowed.role),
            ("skill", stamp.skill, allowed.skill),
            ("skill_version", stamp.skill_version, allowed.skill_version),
            ("profile", stamp.profile, allowed.profile),
            ("kind", stamp.kind, allowed.kind),
        )
        if got != want
    ]
    if stamp.model not in allowed.models:
        wrong.append("model")
    return f"the stamp differs in: {', '.join(wrong)}" if wrong else None
