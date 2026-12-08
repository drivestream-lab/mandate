"""A non-merge decision is a holder's verdict on the head."""

from datetime import UTC, datetime

import pytest

from src.engine.gates.non_merge_rules import (
    APPROVE_OPTION,
    REQUEST_CHANGES_OPTION,
    decision_from_review,
)
from src.models.gate_models import PullRequestRef
from src.models.signoff_models import (
    PullRequestSnapshot,
    PullReview,
    ReviewerKindType,
    ReviewStateType,
)

_HEAD = "a" * 40
_HOLDERS = frozenset({"holder[bot]"})


def _snapshot(who: str, state: ReviewStateType, commit: str = _HEAD) -> PullRequestSnapshot:
    review = PullReview(
        review_id=1,
        reviewer=who,
        reviewer_kind=ReviewerKindType.BOT,
        state=state,
        commit_id=commit,
        body="",
        submitted_at=datetime(2026, 11, 27, tzinfo=UTC),
        edited=False,
    )
    return PullRequestSnapshot(
        owner="o",
        ref=PullRequestRef(repo="r", number=1),
        base_ref="develop",
        head_sha=_HEAD,
        labels=(),
        is_draft=True,
        reviews=(review,),
    )


@pytest.mark.req("REQ-121")
def test_a_holders_verdict_on_the_head_is_the_decision() -> None:
    approve = decision_from_review(_snapshot("holder[bot]", ReviewStateType.APPROVED), _HOLDERS)
    no = decision_from_review(_snapshot("holder[bot]", ReviewStateType.CHANGES_REQUESTED), _HOLDERS)
    assert approve is not None and approve.option_id == APPROVE_OPTION
    assert no is not None and no.option_id == REQUEST_CHANGES_OPTION


@pytest.mark.req("REQ-121")
def test_a_comment_a_stale_review_or_a_non_holder_is_no_decision() -> None:
    assert (
        decision_from_review(_snapshot("holder[bot]", ReviewStateType.COMMENTED), _HOLDERS) is None
    )
    stale = _snapshot("holder[bot]", ReviewStateType.APPROVED, commit="b" * 40)
    assert decision_from_review(stale, _HOLDERS) is None
    assert decision_from_review(_snapshot("other", ReviewStateType.APPROVED), _HOLDERS) is None
