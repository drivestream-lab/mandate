"""What Mandate records and takes back around a gate's sign. Pure: no IO, no clock.

The decider's decision is one ledger decision record naming the gate, the pull request, the
facts head H, what the decider was shown (`superseded_id`, check.py's drop list) and the accepted
risks it quoted. Mandate's App signs only what that record covers (design w2-r6b-gate-wiring 3.4,
3.6, 3.12).
"""

import hashlib
from collections.abc import Sequence
from datetime import datetime

from src.models.gate_models import PullRequestRef
from src.models.gate_sign_models import GateDecision
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference, RungType
from src.models.signoff_models import PullRequestSnapshot, ReviewStateType

APPROVE_CHOICE = "approve"
REQUEST_CHANGES_CHOICE = "request_changes"
_DECISION_WORKFLOW = "gate-decision/1"
SUPERSEDED_EVIDENCE = "superseded-id"
DROP_EVIDENCE = "drop-list"
NONE_SHOWN = "none"


def own_new_approves(
    snapshot: PullRequestSnapshot, app_login: str, before: frozenset[int]
) -> tuple[int, ...]:
    """The Approves of Mandate's own App on the current head that were not there before it signed.

    Only these are taken back when the check fails after signing: never another reviewer's review,
    and never an Approve of the App's that stood before this attempt.
    """
    return tuple(
        review.review_id
        for review in snapshot.reviews
        if review.reviewer == app_login
        and review.state is ReviewStateType.APPROVED
        and review.commit_id == snapshot.head_sha
        and review.review_id not in before
    )


def gate_decision_role(gate: str, ref: PullRequestRef) -> str:
    """The role a gate decision is recorded under: this gate on this pull request."""
    return f"gate-decision:{gate} {ref.repo}#{ref.number}"


def _evidence(kind: str, text: str) -> EvidenceReference:
    return EvidenceReference(
        kind=kind, reference=text, digest=hashlib.sha256(text.encode("utf-8")).hexdigest()
    )


def gate_decision_record(
    gate: str,
    ref: PullRequestRef,
    facts_head: str,
    member: str,
    choice: str,
    accepted_risks: Sequence[str],
    superseded_id: str | None,
    drop: Sequence[str],
    model: str,
    decided_at: datetime,
) -> DecisionRecord:
    """The decider member's decision on the facts head H, as shown: with `superseded_id` and
    check.py's drop list, and each accepted risk quoted."""
    return DecisionRecord(
        actor=member,
        role=gate_decision_role(gate, ref),
        rung=RungType.L2,
        options_offered=(
            DecisionOption(option_id=APPROVE_CHOICE, description="Approve this head"),
            DecisionOption(option_id=REQUEST_CHANGES_CHOICE, description="Do not approve"),
        ),
        choice=choice,
        reasons=(f"the decider chose {choice} on {facts_head}", *accepted_risks),
        evidence=(
            _evidence(SUPERSEDED_EVIDENCE, superseded_id or NONE_SHOWN),
            _evidence(DROP_EVIDENCE, "\n".join(drop)),
        ),
        target_version=facts_head,
        workflow_version=_DECISION_WORKFLOW,
        model_version=model,
        decided_at=decided_at,
    )


def gate_decision_view(record: DecisionRecord | None) -> GateDecision | None:
    """The ledger's decision as the sign step compares it, or None when there is none or it does
    not carry both pieces of evidence once."""
    if record is None:
        return None
    kinds = {item.kind: item for item in record.evidence}
    superseded, listed = kinds.get(SUPERSEDED_EVIDENCE), kinds.get(DROP_EVIDENCE)
    if superseded is None or listed is None or len(record.evidence) != 2:
        return None
    return GateDecision(
        head=record.target_version,
        approve=record.choice == APPROVE_CHOICE,
        superseded_id=None if superseded.reference == NONE_SHOWN else superseded.reference,
        drop=tuple(listed.reference.splitlines()),
        accepted_risks=tuple(record.reasons[1:]),
    )
