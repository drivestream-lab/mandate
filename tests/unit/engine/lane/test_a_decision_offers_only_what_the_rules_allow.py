"""Options that break a hard rule are never offered; the call is checked again after it is made."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from src.engine.lane.decision_rules import (
    CommentFact,
    RefusalType,
    call_refusal,
    decision_key,
    held,
    human_intervened,
    offered_options,
    promote_option,
    promoted_n,
)
from src.models.lane_models import DecisionPointType, ReadinessFacts

pytestmark = pytest.mark.req("REQ-23")


def _facts(**changes: object) -> ReadinessFacts:
    base = {
        "promoted_prd_present": True,
        "unanswered_blocking": 0,
        "prd_candidates": (1, 2),
        "rounds_used": 1,
        "max_rounds": 3,
        "red_team_done": True,
        "visits": 3,
        "visit_cap": 36,
    }
    return ReadinessFacts.model_validate({**base, **changes})


def _ids(point: DecisionPointType, facts: ReadinessFacts, **kw: Any) -> set[str]:
    return {o.option_id for o in offered_options(point, facts, 4, **kw)}


def test_sign_is_not_offered_with_a_blocking_question_or_an_unpromoted_prd() -> None:
    assert "sign" in _ids(DecisionPointType.SIGN_GATE, _facts())
    assert "sign" not in _ids(DecisionPointType.SIGN_GATE, _facts(unanswered_blocking=1))
    assert "sign" not in _ids(DecisionPointType.SIGN_GATE, _facts(promoted_prd_present=False))
    assert _ids(DecisionPointType.AUTHORISE_ACTION, _facts(promoted_prd_present=False)) == {
        "escalate"
    }


def test_a_lone_candidate_cannot_be_promoted_before_its_red_team_and_skip_is_never_offered_by_v0() -> (
    None
):
    lone = _facts(prd_candidates=(1,), red_team_done=False)
    ids = _ids(DecisionPointType.ROUTE_OUTCOME, lone)
    assert "rival-shape" in ids and "promote n=1" not in ids and "red-team: skip" not in ids
    assert "red-team: skip" in _ids(
        DecisionPointType.ROUTE_OUTCOME, lone, red_team_skip_allowed=True
    )


def test_after_the_red_team_the_decider_names_n_and_a_blocking_question_means_another_round() -> (
    None
):
    ids = _ids(DecisionPointType.ROUTE_OUTCOME, _facts())
    assert {"promote n=1", "promote n=2", "revise"} <= ids and "rival-shape" not in ids
    blocked = _ids(DecisionPointType.ROUTE_OUTCOME, _facts(unanswered_blocking=2))
    assert blocked == {"answer", "escalate"}
    spent = _ids(DecisionPointType.ROUTE_OUTCOME, _facts(unanswered_blocking=2, rounds_used=3))
    assert spent == {"escalate"}


def test_a_call_that_breaks_a_rule_is_refused_after_it_is_made() -> None:
    facts = _facts(unanswered_blocking=1)
    offered = offered_options(DecisionPointType.SIGN_GATE, _facts(), 4)
    assert (
        call_refusal(DecisionPointType.SIGN_GATE, "sign", facts, offered)
        is RefusalType.UNANSWERED_BLOCKING
    )
    assert (
        call_refusal(DecisionPointType.SIGN_GATE, "bogus", _facts(), offered)
        is RefusalType.NOT_OFFERED
    )
    assert (
        call_refusal(DecisionPointType.SIGN_GATE, "escalate", _facts(), offered)
        is RefusalType.DECIDER_UNSURE
    )
    assert (
        call_refusal(DecisionPointType.SIGN_GATE, "sign", _facts(visits=36), offered)
        is RefusalType.VISIT_CAP
    )
    assert call_refusal(DecisionPointType.SIGN_GATE, "sign", _facts(), offered) is None
    assert (
        call_refusal(
            DecisionPointType.SIGN_GATE, "sign", _facts(promoted_prd_present=False), offered
        )
        is RefusalType.UNPROMOTED_PRD
    )


def test_promote_names_are_read_back_and_a_lone_candidate_is_refused() -> None:
    assert promoted_n(promote_option(2)) == 2 and promoted_n("promote n=x") is None
    lone = _facts(prd_candidates=(1,), red_team_done=False)
    offered = offered_options(DecisionPointType.ROUTE_OUTCOME, _facts(), 4)
    got = call_refusal(DecisionPointType.ROUTE_OUTCOME, "promote n=1", lone, offered)
    assert got is RefusalType.RED_TEAM_REQUIRED or got is RefusalType.NOT_OFFERED


def test_only_a_person_after_the_notice_counts_as_a_human() -> None:
    t0 = datetime(2026, 12, 3, tzinfo=UTC)
    notice = CommentFact(comment_id="n", author_type="agent", author_agent_id="dc", created_at=t0)
    agent = CommentFact(
        comment_id="a",
        author_type="agent",
        author_agent_id="x",
        created_at=t0 + timedelta(seconds=1),
    )
    system = CommentFact(
        comment_id="s",
        author_type="system",
        author_agent_id=None,
        created_at=t0 + timedelta(seconds=2),
    )
    early = CommentFact(
        comment_id="e",
        author_type="user",
        author_agent_id=None,
        created_at=t0 - timedelta(seconds=5),
    )
    person = CommentFact(
        comment_id="p",
        author_type="user",
        author_agent_id=None,
        created_at=t0 + timedelta(seconds=3),
    )
    assert not human_intervened([notice, agent, system, early], "n")
    assert human_intervened([notice, agent, person], "n")


def test_hold_is_a_label_or_a_blocked_status_and_keys_are_stable() -> None:
    assert (
        held(["hold"], False, "hold") and held([], True, "hold") and not held(["x"], False, "hold")
    )
    assert decision_key("run-readiness", 3, 2) == "decision:run-readiness:3:2"


def test_a_missing_notice_fails_closed_as_a_person_stepping_in() -> None:
    only = CommentFact(comment_id="x", author_type="agent", author_agent_id="a")
    assert human_intervened([only], "gone")
    assert human_intervened([], "gone")
