"""Only GitHub's 404 for a team is read as unreadable membership; every other fault fails the
check closed, and a signer whose account id is unknown cannot be compared with the authors."""

from datetime import UTC, datetime

import pytest

from src.business_services.gates.reviewers_service import ReviewersService
from src.engine.gates.reviewers_rules import team_unreadable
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
from tests.unit.engine.gates.reviewers_support import HEAD


@pytest.mark.req("REQ-121")
def test_a_404_alone_is_tolerated() -> None:
    assert team_unreadable(404) is True


@pytest.mark.req("REQ-121")
@pytest.mark.parametrize("status", [403, 401, 429, 500, 502, 503, None])
def test_a_403_a_429_a_5xx_or_a_paging_failure_is_not_tolerated(status: int | None) -> None:
    assert team_unreadable(status) is False


def _snapshot(reviewer_id: int | None) -> PullRequestSnapshot:
    return PullRequestSnapshot(
        owner="drivestream-lab",
        ref=PullRequestRef(repo="r", number=1),
        base_ref="develop",
        head_sha=HEAD,
        labels=(),
        is_draft=False,
        reviews=(
            PullReview(
                review_id=1,
                reviewer="signer",
                reviewer_id=reviewer_id,
                reviewer_kind=ReviewerKindType.USER,
                state=ReviewStateType.APPROVED,
                commit_id=HEAD,
                body="",
                submitted_at=datetime(2026, 12, 1, tzinfo=UTC),
                edited=False,
            ),
        ),
    )


_RULE = GateRule(
    gate=GateIdType.CLOSURE,
    branch="develop",
    rung=RungType.L0,
    holders=frozenset({"signer"}),
    artifact_paths=("p",),
)


@pytest.mark.req("REQ-121")
def test_a_signer_without_an_account_id_fails_closed() -> None:
    reason = ReviewersService.signer_authorship_failure(
        _snapshot(None), _RULE, "signer", frozenset({7}), frozenset()
    )
    assert reason is not None and "no account id" in reason


@pytest.mark.req("REQ-121")
def test_a_signer_who_is_an_author_fails_and_one_who_is_not_passes() -> None:
    check = ReviewersService.signer_authorship_failure
    assert check(_snapshot(7), _RULE, "signer", frozenset({7}), frozenset()) is not None
    assert check(_snapshot(8), _RULE, "signer", frozenset({7}), frozenset()) is None
