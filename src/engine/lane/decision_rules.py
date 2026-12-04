"""Pure rules for the decision flow: which options a decision point offers, the hard checks run
on a call, the human-intervention reading and the idempotency keys.

Mandate never judges (ER-04): these are typed comparisons over facts Mandate computed. An option
that would break a hard rule is never offered, and the post-call check refuses it again as a
second guard.
"""

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from src.models.gate_models import BriefOption
from src.models.lane_models import DecisionPointType, ReadinessFacts
from src.models.role_output_models import CallStamp

ESCALATE = "escalate"
PROCEED = "proceed"
REVISE = "revise"
RIVAL_SHAPE = "rival-shape"
ANSWER = "answer"
SIGN = "sign"
PASS = "pass"
SKIPPED = "skipped"
RED_TEAM_SKIP = "red-team: skip"
PROMOTE_PREFIX = "promote n="
HUMAN_AUTHOR_TYPE = "user"
"""Paperclip's `authorType` for a comment a person wrote through a board session or key."""


class RefusalType(StrEnum):
    """Why Mandate refused to act on a call; each one stops the item for a human."""

    NOT_OFFERED = "call-not-offered"
    UNANSWERED_BLOCKING = "unanswered-blocking-question"
    UNPROMOTED_PRD = "unpromoted-prd"
    ON_EXHAUSTED = "on-exhausted"
    VISIT_CAP = "visit-cap-reached"
    DECIDER_UNSURE = "decider-unsure"
    CALL_INVALID = "call-invalid"
    RED_TEAM_REQUIRED = "unred-teamed-prd"


class CommentFact(BaseModel):
    """What the human reading needs of one issue comment, and nothing of its text."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    comment_id: str
    author_type: str | None
    author_agent_id: str | None
    created_at: datetime | None = None


def promote_option(n: int) -> str:
    return f"{PROMOTE_PREFIX}{n}"


def promoted_n(option: str) -> int | None:
    """The n a promote option names, or None when the option is not a promote."""
    if option.startswith(PROMOTE_PREFIX) and option[len(PROMOTE_PREFIX) :].isdigit():
        return int(option[len(PROMOTE_PREFIX) :])
    return None


def _option(option_id: str, description: str, impact: str) -> BriefOption:
    return BriefOption(option_id=option_id, description=description, impact=impact)


def offered_options(
    point: DecisionPointType,
    facts: ReadinessFacts,
    n_max: int,
    readiness_passed: bool = False,
    red_team_skip_allowed: bool = False,
    readiness_outcome: str | None = None,
    recommend: str | None = None,
    recommend_n: int | None = None,
) -> tuple[BriefOption, ...]:
    """The options Mandate puts to the decider at this point, computed from typed facts only.

    Never offered: sign or authorise without a promoted PRD, any write or sign with an unanswered
    blocking question, promote of a lone un-red-teamed candidate, a revise past the round limit,
    a rival past n-max. `red-team: skip` appears only when policy allows it (v0 does not).

    At the route after readiness the flow is the handoff's: the pin edge of `readiness_outcome` is
    the only way on, so the decider may confirm it or escalate. It chooses among alternatives only
    where the skill itself defines a choice, after a pass (red-team a rival, or promote).
    """
    escalate = _option(ESCALATE, "Stop and hand this to a person", "The item waits for a human")
    blocked = facts.unanswered_blocking > 0
    if facts.visits >= facts.visit_cap:
        return (escalate,)
    match point:
        case DecisionPointType.START_STEP:
            return (_option(PROCEED, "Start this step", "The step's agent is assigned"), escalate)
        case DecisionPointType.OUTLINE_GATE:
            return (
                _option(
                    PASS, "Proceed: the outline gate records pass", "The walk goes to write-prd"
                ),
                escalate,
            )
        case DecisionPointType.AUTHORISE_ACTION:
            if not facts.promoted_prd_present:
                return (escalate,)
            return (
                _option(PROCEED, "Authorise the pull request", "A ready PR is opened"),
                escalate,
            )
        case DecisionPointType.SIGN_GATE:
            if blocked or not facts.promoted_prd_present:
                return (escalate,)
            return (
                _option(SIGN, "Sign the PRD gate", "The PRD merges into develop"),
                _option(REVISE, "Do not sign; revise", "The walk returns to write-prd"),
                escalate,
            )
        case DecisionPointType.ROUTE_OUTCOME:
            if readiness_outcome is not None:
                return _edge_options(
                    facts, readiness_outcome, n_max, red_team_skip_allowed, escalate,
                    recommend, recommend_n,
                )  # fmt: skip
            return _route_options(facts, n_max, readiness_passed, red_team_skip_allowed, escalate)


def _edge_options(
    facts: ReadinessFacts,
    outcome: str,
    n_max: int,
    skip_allowed: bool,
    escalate: BriefOption,
    recommend: str | None = None,
    recommend_n: int | None = None,
) -> tuple[BriefOption, ...]:
    """Where the handoff's outcome sends the walk, as the one option offered (plus escalate)."""
    latest = max(facts.prd_candidates, default=0)
    rounds_left = facts.rounds_used < facts.max_rounds
    if outcome == "needs-input":
        if not rounds_left:
            return (escalate,)
        return (_option(ANSWER, "Run readiness again so the challenger answers", "A new round starts"), escalate)  # fmt: skip
    if outcome in ("findings", "pass") and recommend == "rival":
        # A rival is a new candidate and starts its own rounds, so the rounds used on the lone
        # candidate do not count against it.
        if not latest or latest >= n_max or len(facts.prd_candidates) != 1:
            return (escalate,)
        return (_option(RIVAL_SHAPE, f"Draft the rival n={latest + 1}", "A rival is drafted"), escalate)  # fmt: skip
    if outcome in ("findings", "pass") and recommend == "promote":
        if recommend_n is None or recommend_n not in facts.prd_candidates:
            return (escalate,)
        if facts.unanswered_blocking > 0 or len(facts.prd_candidates) < 2:
            return (escalate,)
        return (_option(promote_option(recommend_n), f"Promote n={recommend_n}", "write-prd promotes n"), escalate)  # fmt: skip
    if outcome == "findings":
        if not rounds_left or not latest:
            return (escalate,)
        return (_option(REVISE, f"Revise n={latest}", "write-prd folds the answers"), escalate)
    if outcome == "pass":
        if facts.unanswered_blocking > 0:
            return (escalate,)
        chosen = _route_options(facts, n_max, True, skip_allowed, escalate)
        return tuple(o for o in chosen if o.option_id not in (REVISE, ANSWER))
    return (escalate,)


def _route_options(
    facts: ReadinessFacts,
    n_max: int,
    readiness_passed: bool,
    skip_allowed: bool,
    escalate: BriefOption,
) -> tuple[BriefOption, ...]:
    if facts.unanswered_blocking > 0:
        if facts.rounds_used >= facts.max_rounds:
            return (escalate,)
        return (
            _option(ANSWER, "Run readiness again so the challenger answers", "A new round starts"),
            escalate,
        )
    options: list[BriefOption] = []
    latest = max(facts.prd_candidates, default=0)
    lone = len(facts.prd_candidates) == 1
    if facts.rounds_used < facts.max_rounds and latest:
        options.append(_option(REVISE, f"Revise n={latest}", "write-prd folds the answers"))
    if latest and latest < n_max and lone and not facts.red_team_done:
        options.append(
            _option(RIVAL_SHAPE, f"Draft the rival n={latest + 1}", "A rival is drafted")
        )
    if lone and not facts.red_team_done and skip_allowed:
        options.append(_option(RED_TEAM_SKIP, "Skip the red team", "The PM records a skip"))
    if not lone or facts.red_team_done:
        for n in facts.prd_candidates:
            options.append(_option(promote_option(n), f"Promote n={n}", "write-prd promotes n"))
    if readiness_passed and facts.promoted_prd_present:
        options.append(_option(PROCEED, "Follow the pass edge", "The PR action is next"))
    return (*options, escalate)


def call_refusal(
    point: DecisionPointType,
    option: str,
    facts: ReadinessFacts,
    offered: Sequence[BriefOption],
) -> RefusalType | None:
    """The second guard, run after the call: why Mandate refuses to act on `option`, or None.

    An escalate is not refused: it is a call, and it stops the item (`decider-unsure`)."""
    if option == ESCALATE:
        return RefusalType.DECIDER_UNSURE
    if option not in {item.option_id for item in offered}:
        return RefusalType.NOT_OFFERED
    if facts.visits >= facts.visit_cap:
        return RefusalType.VISIT_CAP
    if option in (SIGN, PROCEED) and point is DecisionPointType.SIGN_GATE:
        if not facts.promoted_prd_present:
            return RefusalType.UNPROMOTED_PRD
    # Only a sign and a promote wait for the blocking questions: a revise is how their answers are
    # folded in, and a hop's own outcome is routed whatever is still open.
    if option == SIGN or promoted_n(option) is not None:
        if facts.unanswered_blocking > 0:
            return RefusalType.UNANSWERED_BLOCKING
    if (n := promoted_n(option)) is not None:
        if n not in facts.prd_candidates:
            return RefusalType.NOT_OFFERED
        if len(facts.prd_candidates) == 1 and not facts.red_team_done:
            return RefusalType.RED_TEAM_REQUIRED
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
