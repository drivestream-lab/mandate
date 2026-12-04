"""Property: whatever the facts, an option Mandate offers (except escalate) passes the second guard."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from src.engine.lane.decision_rules import (
    AllowedStamp,
    call_refusal,
    offered_options,
    stamp_problem,
)
from src.models.lane_models import DecisionPointType, ReadinessFacts
from src.models.role_output_models import CallStamp

pytestmark = pytest.mark.req("REQ-23")

_FACTS = st.builds(
    ReadinessFacts,
    promoted_prd_present=st.booleans(),
    unanswered_blocking=st.integers(0, 3),
    prd_candidates=st.sampled_from([(), (1,), (1, 2), (1, 2, 3), (1, 2, 3, 4)]),
    rounds_used=st.integers(0, 4),
    max_rounds=st.just(3),
    red_team_done=st.booleans(),
    visits=st.integers(0, 40),
    visit_cap=st.just(36),
)


@given(
    facts=_FACTS,
    point=st.sampled_from(list(DecisionPointType)),
    passed=st.booleans(),
    skip=st.booleans(),
)
def test_no_offered_option_breaks_a_hard_rule(
    facts: ReadinessFacts, point: DecisionPointType, passed: bool, skip: bool
) -> None:
    options = offered_options(point, facts, 4, readiness_passed=passed, red_team_skip_allowed=skip)
    assert options and options[-1].option_id == "escalate"
    for option in options[:-1]:
        assert call_refusal(point, option.option_id, facts, options) is None, option.option_id


_ALLOWED = AllowedStamp(
    role="intent-decider",
    skill="sign-gate",
    skill_version="3.0.0-rc.5",
    profile="mandate",
    kind="initiative",
    models=("claude-haiku-5-5",),
)


def _stamp(**changes: str) -> CallStamp:
    base = {
        "role": "intent-decider",
        "skill": "sign-gate",
        "skill_version": "3.0.0-rc.5",
        "profile": "mandate",
        "kind": "initiative",
        "model": "claude-haiku-5-5",
    }
    return CallStamp.model_validate({**base, **changes})


def test_only_the_allowed_stamp_signs() -> None:
    assert stamp_problem(_stamp(), _ALLOWED) is None
    assert stamp_problem(None, _ALLOWED) is not None
    for field in ("role", "skill", "skill_version", "profile", "kind", "model"):
        assert field in (stamp_problem(_stamp(**{field: "other"}), _ALLOWED) or "")
