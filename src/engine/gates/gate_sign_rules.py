"""When a sign resumes, restarts or stops, decided from the ledger's steps and GitHub's timeline
(design w2-r6b-gate-wiring 3.4, 3.7). Pure: no IO, no clock of Mandate's own.

The memory of a sign is its ledger entries. The epoch is the count of epoch-advancing entries;
each advance is once-keyed on the epoch it closes. A dismissal is final: a head closed by a
dismissal, an abandoned interrupted sign or a foreign Approve is never signed again, whatever
else the ledger holds. Only a new head (a push) is signed.
"""

import hashlib
from collections.abc import Mapping, Sequence
from datetime import datetime

from src.engine.lane.forge_rules import (
    FORGE_APP_PERMISSIONS,
    GATE_APP_PERMISSIONS,
    permission_problems,
)
from src.models.gate_sign_models import (
    ADVANCING,
    CLOSING,
    GateDecision,
    GateStep,
    GateStepType,
    ResumePoint,
    ResumeType,
    SignAction,
    SignActionType,
)
from src.models.merge_gate_models import PushScan, SignEntry, TimelineEvent
from src.models.signoff_models import PullReview, ReviewStateType

PUSH_KINDS = frozenset(
    {
        "head_ref_force_pushed",
        "head_ref_deleted",
        "head_ref_restored",
        "reopened",
        "base_ref_changed",
        "base_ref_force_pushed",
    }
)
"""Timeline events that can bring a head back to a commit it had before."""

BENIGN_KINDS = frozenset(
    {
        "labeled",
        "unlabeled",
        "commented",
        "reviewed",
        "review_requested",
        "review_request_removed",
        "assigned",
        "unassigned",
        "committed",
        "mentioned",
        "subscribed",
        "unsubscribed",
        "referenced",
        "cross-referenced",
        "renamed",
        "ready_for_review",
        "review_dismissed",
        "milestoned",
        "demilestoned",
        "closed",
        "head_ref_cleaned",
    }
)
"""Timeline events known not to move a head. Any kind in neither list fails closed."""

STATUS_LIMIT = 140


def cap_reason(reasons: Sequence[str], limit: int = STATUS_LIMIT) -> str:
    """The reasons joined, cut to GitHub's status description limit."""
    text = "; ".join(reasons)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def current_epoch(steps: Sequence[GateStep]) -> int:
    """How many epoch-advancing entries exist (the once-keys keep it one per closed epoch)."""
    return sum(1 for step in steps if step.step in ADVANCING)


def key_prefix(repo: str, pull_request: int, gate: str) -> str:
    return f"{repo}#{pull_request}:{gate}"


def advance_key(repo: str, pull_request: int, gate: str, epoch: int) -> str:
    """The unique key of the one advance out of this epoch."""
    return f"advance:{key_prefix(repo, pull_request, gate)}:{epoch}"


def signing_key(repo: str, pull_request: int, gate: str, head: str, epoch: int) -> str:
    """The unique key of the one `signing` entry of a head in an epoch."""
    return f"signing:{key_prefix(repo, pull_request, gate)}:{head}:{epoch}"


def resume_claim_key(repo: str, pull_request: int, gate: str, head: str, epoch: int, n: int) -> str:
    return f"resuming:{key_prefix(repo, pull_request, gate)}:{head}:{epoch}:{n}"


def closed_heads(steps: Sequence[GateStep]) -> frozenset[str]:
    """Heads a dismissal or an abandoned sign closed: Mandate never signs them again."""
    return frozenset(step.head for step in steps if step.step in CLOSING)


def closed_refusal(steps: Sequence[GateStep], head: str) -> str | None:
    if head in closed_heads(steps):
        return (
            f"{head} was closed by a dismissal or an Approve that is not Mandate's; "
            "Mandate does not sign it again, only a new head"
        )
    return None


def _flow(steps: Sequence[GateStep]) -> list[GateStep]:
    return [step for step in steps if step.step is not GateStepType.EVALUATED]


def anchor_for(
    events: Sequence[TimelineEvent], created_at: datetime, ceiling: datetime | None
) -> tuple[int, datetime]:
    """The point a step records: the highest event id (and its GitHub time) seen, never later
    than `ceiling` (the Approve's submitted_at) once an Approve exists; with none, the pull
    request's own creation."""
    seen = [event for event in events if ceiling is None or event.created_at <= ceiling]
    if not seen:
        return 0, created_at
    top = max(seen, key=lambda event: event.event_id)
    return top.event_id, top.created_at


def scan_since(
    events: Sequence[TimelineEvent], anchor_id: int, anchor_at: datetime | None
) -> tuple[TimelineEvent, ...]:
    """Events GitHub shows after the anchor: a higher id, or a later GitHub time. The two are
    each enough, so a skew cannot hide an event."""
    return tuple(
        event
        for event in events
        if event.event_id > anchor_id or (anchor_at is not None and event.created_at > anchor_at)
    )


def scan_problems(scan: PushScan) -> tuple[str, ...]:
    """Why a scan cannot show that nothing moved: an incomplete timeline, a push-class event, or
    a kind this code does not know (never skipped)."""
    out: list[str] = []
    if not scan.complete:
        out.append("the pull request's timeline was not read to its end")
    for event in scan.events:
        if event.kind in PUSH_KINDS:
            out.append(f"{event.kind} at {event.created_at.isoformat()}")
        elif event.kind not in BENIGN_KINDS:
            out.append(f"an event of a kind this code does not know ({event.kind})")
    return tuple(out)


def resume_point(
    steps: Sequence[GateStep], pr_head: str, timeline: Sequence[TimelineEvent], complete: bool
) -> ResumePoint:
    """Step 0 of the sign. Fresh when nothing is recorded since the last advance; otherwise the
    sign goes on after its last step only if the head is the recorded one, the timeline is read
    to its end, and GitHub shows no push-class event after the last step's anchor. Anything else
    restarts at step 1 and names why."""
    flow = _flow(steps)
    if not flow or flow[-1].step in ADVANCING:
        return ResumePoint(kind=ResumeType.FRESH, after=None, head=None, reason="nothing recorded")
    last = flow[-1]
    since = scan_since(timeline, last.anchor_id, last.anchor_at)
    problems = scan_problems(PushScan(events=since, complete=complete))
    if pr_head != last.head:
        problems = (f"the head is {pr_head}, not the recorded {last.head}", *problems)
    if problems:
        return ResumePoint(
            kind=ResumeType.RESTART, after=None, head=last.head, reason="; ".join(problems)
        )
    return ResumePoint(kind=ResumeType.CONTINUE, after=last.step, head=last.head, reason="")


def body_digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def sign_resume_action(
    reviews: Sequence[PullReview], gate_app: str, head: str, digest: str
) -> SignAction:
    """What an interrupted sign (a `signing` entry with no review id) does: adopt the one Approve
    of the gate App on H' whose body digest is the recorded one; post once when there is none; stop
    when any gate App review on H' differs or there are several. Another login's review is never
    considered."""
    own = [
        review
        for review in reviews
        if review.reviewer.casefold() == gate_app.casefold()
        and review.commit_id == head
        and review.state in {ReviewStateType.APPROVED, ReviewStateType.DISMISSED}
    ]
    matching = [review for review in own if body_digest(review.body) == digest]
    if len(matching) < len(own) or len(matching) > 1:
        return SignAction(
            kind=SignActionType.ABANDON,
            review_id=None,
            reason="the gate App has a differing or several reviews on the head",
        )
    if matching:
        found = matching[0]
        if found.state is ReviewStateType.DISMISSED:
            return SignAction(
                kind=SignActionType.ABANDON, review_id=found.review_id, reason="it was dismissed"
            )
        return SignAction(kind=SignActionType.ADOPT, review_id=found.review_id, reason="")
    return SignAction(kind=SignActionType.POST, review_id=None, reason="")


def sign_entry_of(steps: Sequence[GateStep]) -> SignEntry | None:
    """The sign entry as the check binds an Approve to it: its review and head, and whether no
    advance has come after it (the Approve belongs to the current epoch)."""
    ordered = [step for step in steps if step.step is not GateStepType.EVALUATED]
    for index in range(len(ordered) - 1, -1, -1):
        entry = ordered[index]
        if entry.step is GateStepType.SIGNED and entry.review_id is not None:
            later = any(step.step in ADVANCING for step in ordered[index + 1 :])
            return SignEntry(review_id=entry.review_id, head=entry.head, current=not later)
    return None


def dismissed_signed_review(steps: Sequence[GateStep], reviews: Sequence[PullReview]) -> int | None:
    """The review id of the current epoch's sign entry when GitHub shows it DISMISSED, else None."""
    entry = sign_entry_of(steps)
    if entry is None or not entry.current:
        return None
    for review in reviews:
        if review.review_id == entry.review_id and review.state is ReviewStateType.DISMISSED:
            return review.review_id
    return None


def hand_dismissed_review(
    resume: ResumePoint, steps: Sequence[GateStep], reviews: Sequence[PullReview]
) -> int | None:
    """The current sign's review when a person dismissed it by hand, else None. A push is read
    first: when the resume point is a restart, GitHub's own stale dismissal of an Approve on a
    push (the ruleset's `dismiss_stale_reviews_on_push`) is the push, never a hand dismissal that
    would close the head for good."""
    if resume.kind is ResumeType.RESTART:
        return None
    return dismissed_signed_review(steps, reviews)


def drop_commit_failure(status: int | None, detail: str) -> str:
    """Why a drop commit that GitHub refused signs nothing: the branch moved under it (another
    run's drop commit, or a push), or GitHub answered otherwise. Always a refusal, never a sign."""
    if status == 422:
        return f"the drop could not be committed, the head moved ({detail})"
    return f"the drop could not be committed ({detail})"


def decision_refusals(
    decision: GateDecision | None,
    facts_head: str,
    superseded_id: str | None,
    drop: Sequence[str],
) -> tuple[str, ...]:
    """Why the ledger's decision does not cover what is about to be signed: none, another head,
    not an approve, or a `superseded_id` or drop list other than the decider was shown."""
    if decision is None:
        return ("the decider has recorded no decision for this head",)
    out: list[str] = []
    if decision.head != facts_head:
        out.append("the decision is for another head")
    if not decision.approve:
        out.append("the decider did not approve")
    if decision.superseded_id != superseded_id:
        out.append("the superseded id is not the one the decider was shown")
    if list(decision.drop) != list(drop):
        out.append("the drop list is not the one the decider was shown")
    return tuple(out)


def startup_permission_problems(
    forge_granted: Mapping[str, str] | None,
    gate_granted: Mapping[str, str] | None,
    unreadable: Sequence[str],
) -> tuple[str, ...]:
    """What stops a process at start: each permission a configured App lacks, and each App whose
    permissions cannot be read. `None` is an App that is not configured; the routes that need it
    refuse by name, and the other App's permissions are still judged."""
    out: list[str] = [f"the {name} App's permissions cannot be read" for name in unreadable]
    if forge_granted is not None:
        out += permission_problems("forge", FORGE_APP_PERMISSIONS, forge_granted)
    if gate_granted is not None:
        out += permission_problems("gate", GATE_APP_PERMISSIONS, gate_granted)
    return tuple(out)
