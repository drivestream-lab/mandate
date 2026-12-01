"""When the check fails after Mandate signed, only the Approve Mandate's App just gave on this
head is taken back: not another reviewer's, not an older one of the App's, not one on another head.
A dismissed Approve does not count as a standing signoff."""

from datetime import UTC, datetime, timedelta

import pytest

from src.engine.gates.merge_rules import own_new_approves
from src.engine.gates.signoff_rules import assess_signoff
from src.models.gate_models import PullRequestRef
from src.models.ledger_models import RungType
from src.models.signoff_models import (
    GateIdType,
    GateRule,
    PullRequestSnapshot,
    PullReview,
    ReviewerKindType,
    ReviewStateType,
)

_HEAD = "a" * 40
_OTHER = "b" * 40
_NOW = datetime(2026, 12, 1, tzinfo=UTC)
_APP = "mandate-test[bot]"


def _review(review_id: int, who: str, head: str, state: ReviewStateType) -> PullReview:
    return PullReview(
        review_id=review_id,
        reviewer=who,
        reviewer_kind=ReviewerKindType.BOT,
        state=state,
        commit_id=head,
        body="b",
        submitted_at=_NOW + timedelta(seconds=review_id),
        edited=False,
    )


def _snapshot(reviews: tuple[PullReview, ...], draft: bool = False) -> PullRequestSnapshot:
    return PullRequestSnapshot(
        owner="o",
        ref=PullRequestRef(repo="r", number=1),
        base_ref="develop",
        head_sha=_HEAD,
        labels=("closure/approved",),
        is_draft=draft,
        reviews=reviews,
    )


@pytest.mark.req("REQ-63")
def test_only_the_apps_new_approve_on_this_head_is_named() -> None:
    snapshot = _snapshot(
        (
            _review(1, _APP, _HEAD, ReviewStateType.APPROVED),
            _review(2, "someone", _HEAD, ReviewStateType.APPROVED),
            _review(3, _APP, _OTHER, ReviewStateType.APPROVED),
            _review(4, _APP, _HEAD, ReviewStateType.COMMENTED),
            _review(5, _APP, _HEAD, ReviewStateType.APPROVED),
        )
    )
    assert own_new_approves(snapshot, _APP, frozenset({1})) == (5,)
    assert own_new_approves(snapshot, _APP, frozenset({1, 5})) == ()


@pytest.mark.req("REQ-63")
def test_a_dismissed_approve_leaves_no_standing_signoff() -> None:
    rule = GateRule(
        gate=GateIdType.CLOSURE,
        branch="develop",
        rung=RungType.L2,
        holders=frozenset({_APP}),
        artifact_paths=("a.md",),
    )
    dismissed = _snapshot((_review(1, _APP, _HEAD, ReviewStateType.DISMISSED),))
    assessment = assess_signoff(dismissed, rule, frozenset())
    assert assessment.signoff is None
