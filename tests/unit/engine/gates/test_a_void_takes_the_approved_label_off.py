"""A void removes the gate's approved label and only that one: the label set matches a standing
signoff, and another gate's label is never touched."""

from datetime import UTC, datetime, timedelta

import pytest

from src.engine.gates.voiding_rules import approved_label_to_remove, other_holder_approve_stands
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


def _rule(gate: GateIdType) -> GateRule:
    return GateRule(
        gate=gate,
        branch="develop",
        rung=RungType.L2,
        holders=frozenset({"holder"}),
        artifact_paths=("a.md",),
    )


@pytest.mark.req("REQ-42")
def test_the_gates_own_approved_label_is_the_one_removed() -> None:
    labels = ["closure/approved", "closure/revised", "wave/approved"]
    assert approved_label_to_remove(labels, _rule(GateIdType.CLOSURE)) == "closure/approved"


@pytest.mark.req("REQ-42")
def test_nothing_is_removed_when_the_label_is_not_there() -> None:
    assert (
        approved_label_to_remove(["wave/approved", "closure/revised"], _rule(GateIdType.CLOSURE))
        is None
    )
    assert approved_label_to_remove([], _rule(GateIdType.CLOSURE)) is None


def _approve(review_id: int, who: str, head: str = "a" * 40) -> PullReview:
    return PullReview(
        review_id=review_id,
        reviewer=who,
        reviewer_kind=ReviewerKindType.USER,
        state=ReviewStateType.APPROVED,
        commit_id=head,
        body="b",
        submitted_at=datetime(2026, 12, 1, tzinfo=UTC) + timedelta(seconds=review_id),
        edited=False,
    )


def _pull(reviews: tuple[PullReview, ...]) -> PullRequestSnapshot:
    return PullRequestSnapshot(
        owner="o",
        ref=PullRequestRef(repo="r", number=1),
        base_ref="develop",
        head_sha="a" * 40,
        labels=("closure/approved",),
        is_draft=False,
        reviews=reviews,
    )


def _two_holders() -> GateRule:
    return GateRule(
        gate=GateIdType.CLOSURE,
        branch="develop",
        rung=RungType.L2,
        holders=frozenset({"one", "two"}),
        artifact_paths=("a.md",),
    )


@pytest.mark.req("REQ-42")
def test_a_stale_void_keeps_the_label_only_while_another_holders_approve_stands() -> None:
    rule = _two_holders()
    alone = _pull((_approve(1, "one"),))
    assert not other_holder_approve_stands(alone, rule, 1)
    both = _pull((_approve(1, "one"), _approve(2, "two")))
    assert other_holder_approve_stands(both, rule, 1)
    # Not a holder, an Approve on another head, or a later review that is not an Approve: none stands.
    outsider = _pull((_approve(1, "one"), _approve(2, "someone")))
    assert not other_holder_approve_stands(outsider, rule, 1)
    elsewhere = _pull((_approve(1, "one"), _approve(2, "two", "b" * 40)))
    assert not other_holder_approve_stands(elsewhere, rule, 1)
    withdrawn = _pull(
        (
            _approve(1, "one"),
            _approve(2, "two").model_copy(update={"state": ReviewStateType.DISMISSED}),
        )
    )
    assert not other_holder_approve_stands(withdrawn, rule, 1)
