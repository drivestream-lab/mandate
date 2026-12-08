"""What the check posts, from plain values: faults, a lost second read, paging.

These conditions (a 5xx, a rate limit, a change between the read and the post, a list over one
page) cannot be produced on demand against real GitHub, so the pure rules are tested directly.
"""

import pytest

from src.engine.gates.gate_decision_rules import (
    PAGE_SIZE,
    failure,
    failure_after_fault,
    next_page,
    withdrawal_after_fault,
)
from src.engine.gates.gate_sign_rules import STATUS_LIMIT, cap_reason
from src.models.signoff_models import GateDecisionOutcome, GateDecisionStateType

_HEAD = "a" * 40


@pytest.mark.req("REQ-43")
def test_a_fault_after_the_head_is_known_is_a_failure_on_that_head() -> None:
    outcome = failure_after_fault(_HEAD, "GitHubError")
    assert outcome.state is GateDecisionStateType.FAILURE and outcome.head_sha == _HEAD
    assert "GitHubError" in outcome.reason


@pytest.mark.req("REQ-43")
def test_a_success_is_replaced_by_failure_when_the_second_read_failed() -> None:
    posted = GateDecisionOutcome(
        state=GateDecisionStateType.SUCCESS, head_sha=_HEAD, reason="signed", signer="x"
    )
    faulted = withdrawal_after_fault(posted, "GitHubError")
    assert faulted.state is GateDecisionStateType.FAILURE and faulted.head_sha == _HEAD
    assert failure(_HEAD, "why").signer is None


@pytest.mark.req("REQ-43")
def test_a_listing_goes_on_only_after_a_full_page() -> None:
    assert next_page(1, PAGE_SIZE) == 2
    assert next_page(3, PAGE_SIZE - 1) is None
    assert next_page(1, 0) is None


@pytest.mark.req("REQ-43")
def test_every_failed_condition_is_named_and_the_description_is_capped_for_github() -> None:
    reasons = [f"condition-{n}: a reason that is long enough to cross the limit" for n in range(9)]
    capped = cap_reason(reasons)
    assert len(capped) == STATUS_LIMIT and capped.startswith("condition-0")
    assert cap_reason(["one"]) == "one"
