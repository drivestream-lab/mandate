"""What write-prd does next (revise n, a rival n+1, or promote n) comes from the readiness
handoff's signals, checked against the files; rounds are counted per candidate."""

from pathlib import Path

import pytest

from src.engine.lane.decision_rules import offered_options
from src.engine.lane.lane_rules import (
    READINESS_SIGNALS_GUIDE,
    outline_dropped_note,
    readiness_call,
)
from src.engine.workflows.contract_rules import parse_contract
from src.models.lane_models import DecisionPointType, ReadinessCall, ReadinessFacts

pytestmark = pytest.mark.req("REQ-23")

_CONTRACT = parse_contract(
    (Path(__file__).parents[3] / "fixtures" / "lane" / "delivery-contract.yaml").read_text()
)


def _sig(**changes: object) -> dict[str, object]:
    return {"handover": "yes", "red_team": "rival", "recommend": "rival", "n": 1} | changes


def test_a_rival_recommendation_is_read_for_a_lone_candidate() -> None:
    assert readiness_call(_sig(), (1,), 4) == ReadinessCall(
        handover="yes", red_team="rival", recommend="rival", n=1
    )
    assert isinstance(readiness_call(_sig(n=2), (1,), 4), ReadinessCall)  # the new candidate's n


def test_handover_no_means_revise_of_the_latest_candidate() -> None:
    no = _sig(handover="no", red_team="none", recommend="revise", n=2)
    assert isinstance(readiness_call(no, (1, 2), 4), ReadinessCall)
    assert "revise is of the latest candidate n=2" in str(readiness_call(no | {"n": 1}, (1, 2), 4))
    assert "handover no means recommend revise" in str(
        readiness_call(no | {"recommend": "promote"}, (1, 2), 4)
    )


def test_promote_needs_two_candidates_and_a_named_one() -> None:
    promote = _sig(red_team="done", recommend="promote", n=2)
    assert isinstance(readiness_call(promote, (1, 2), 4), ReadinessCall)
    assert "never promoted before its rival" in str(readiness_call(promote, (1,), 4))
    assert "n=3 is not one of the candidates" in str(readiness_call(promote | {"n": 3}, (1, 2), 4))


def test_a_red_team_skip_a_missing_signal_or_the_cap_is_refused_in_mandates_words() -> None:
    assert "skip is not accepted" in str(readiness_call(_sig(red_team="skip"), (1,), 4))
    assert "handover must be yes or no" in str(readiness_call(_sig(handover="maybe"), (1,), 4))
    assert "recommend must be" in str(
        readiness_call({"handover": "yes", "red_team": "rival"}, (1,), 4)
    )
    assert "n must be a whole number" in str(readiness_call(_sig(n="1"), (1,), 4))
    assert "cap of 1" in str(readiness_call(_sig(), (1,), 1))
    assert "a rival needs handover yes" in str(readiness_call(_sig(red_team="done"), (1,), 4))
    assert "only against the one candidate" in str(readiness_call(_sig(), (1, 2), 4))


def _facts(**changes: object) -> ReadinessFacts:
    base = {
        "promoted_prd_present": False, "unanswered_blocking": 0, "prd_candidates": (1,),
        "rounds_used": 3, "max_rounds": 3, "visits": 3, "visit_cap": 36,
    }  # fmt: skip
    return ReadinessFacts.model_validate({**base, **changes})


def _route(facts: ReadinessFacts, recommend: str | None, n: int | None = None) -> set[str]:
    options = offered_options(
        DecisionPointType.ROUTE_OUTCOME, facts, 4,
        readiness_outcome="findings", recommend=recommend, recommend_n=n,
    )  # fmt: skip
    return {o.option_id for o in options}


def test_the_route_offers_exactly_the_mode_the_signals_recommend() -> None:
    assert _route(_facts(rounds_used=1), "revise") == {"revise", "escalate"}
    assert _route(_facts(rounds_used=1), None) == {"revise", "escalate"}  # older handoffs
    assert _route(_facts(rounds_used=1), "rival", 1) == {"rival-shape", "escalate"}
    two = _facts(prd_candidates=(1, 2), red_team_done=True, rounds_used=1)
    assert _route(two, "promote", 2) == {"promote n=2", "escalate"}


def test_a_rival_starts_its_own_rounds_so_used_up_rounds_on_the_lone_candidate_do_not_stop_it() -> (
    None
):
    used_up = _facts(rounds_used=3)
    assert _route(used_up, "rival", 1) == {"rival-shape", "escalate"}
    assert _route(used_up, "revise") == {"escalate"}  # a revise of the same n is still capped
    # The rival is candidate 2, whose rounds start at zero.
    assert _route(_facts(prd_candidates=(1, 2), red_team_done=True, rounds_used=0), "revise") == {
        "revise",
        "escalate",
    }


def test_a_rival_past_the_cap_or_a_promote_with_a_blocker_is_escalate_only() -> None:
    assert _route(_facts(prd_candidates=(1, 2, 3, 4), rounds_used=0), "rival", 4) == {"escalate"}
    blocked = _facts(prd_candidates=(1, 2), red_team_done=True, unanswered_blocking=1)
    assert _route(blocked, "promote", 2) == {"escalate"}
    assert _route(_facts(), "promote", 1) == {"escalate"}  # a lone candidate


def test_the_run_readiness_step_text_names_the_signals_and_the_outline_drop() -> None:
    for word in (
        "handover: yes|no",
        "red_team: rival|done|none",
        "recommend: revise|rival|promote",
    ):
        assert word in READINESS_SIGNALS_GUIDE
    assert "`red_team: skip` is not accepted" in READINESS_SIGNALS_GUIDE
    note = outline_dropped_note(_CONTRACT)
    assert note is not None
    assert "close.drop write-prd: [outline]" in note and "expected and is not a gap" in note
