"""What write-prd does next (revise n, a rival n+1, or promote the PM's chosen n) comes from the
readiness report's manifest (prayog-skills v3.0.0-rc.6), checked against the contract's handoff
mapping and the files; the PM's turn answers the question log through Mandate's policy."""

import json
from pathlib import Path

import pytest

from src.engine.gates.readiness_rules import answer_question, read_questions
from src.engine.lane.decision_rules import offered_options
from src.engine.lane.lane_rules import (
    READINESS_MANIFEST_GUIDE,
    outline_dropped,
    outline_dropped_note,
    question_record_guide,
    readiness_call,
    readiness_manifest,
)
from src.engine.workflows.contract_rules import contract_refusals, parse_contract, parse_workflow
from src.models.lane_models import DecisionPointType, ReadinessCall, ReadinessFacts

pytestmark = pytest.mark.req("REQ-23")

_FIXTURES = Path(__file__).parents[3] / "fixtures" / "lane-rc6"
_CONTRACT = parse_contract((_FIXTURES / "delivery-contract.yaml").read_text())
_WORKFLOW = parse_workflow((_FIXTURES / "workflow.yaml").read_text())


def _manifest(action: str, n: int, outcome: str, **extra: object) -> dict[str, object]:
    return {
        "candidates": [{"n": 1, "handover": "yes"}],
        "red_team": {"verdict": "RIVAL"},
        "recommend": {"action": action, "n": n, "reasons": [{"id": "1", "text": "candidate 1"}]},
        "promote_decision": None,
        "handoff": {"stage": "run-readiness", "outcome": outcome, "next": "write-prd"},
    } | extra


def _report(manifest: dict[str, object]) -> str:
    return (
        "# Readiness\n\n## eval\n\ntext\n\n## manifest\n\n```json\n"
        + json.dumps(manifest)
        + "\n```\n"
    )


def test_the_rc6_pin_loads_with_its_lanes_decision_owners_and_handoff_mapping() -> None:
    assert contract_refusals(_CONTRACT, _WORKFLOW, "sdd-delivery/v3") == ()
    assert _CONTRACT.decision_kinds["promote"].owner == "product-manager"
    assert _CONTRACT.handoff is not None
    assert _CONTRACT.handoff.readiness_outcome["draft-rival"] == "pass"
    assert _WORKFLOW.nodes["write-prd"].outcomes["promoted"] == "prd-pr-action"
    assert _WORKFLOW.nodes["run-readiness"].lane == "pm"


def test_a_rival_is_read_from_the_manifest_for_a_lone_candidate() -> None:
    read = readiness_manifest(_report(_manifest("draft-rival", 2, "pass")))
    assert isinstance(read, dict)
    assert readiness_call(read, _CONTRACT, "pass", (1,), 4) == ReadinessCall(
        handover="yes", red_team="rival", recommend="rival", n=2
    )


def test_the_outcome_must_be_the_contracts_mapping_of_the_action() -> None:
    called = readiness_call(_manifest("revise", 1, "findings"), _CONTRACT, "pass", (1,), 4)
    assert "means outcome findings, not pass" in str(called)
    called = readiness_call(_manifest("revise", 1, "pass"), _CONTRACT, "findings", (1,), 4)
    assert "manifest.handoff.outcome must be findings" in str(called)
    assert "must be one of" in str(
        readiness_call(_manifest("ship", 1, "pass"), _CONTRACT, "pass", (1,), 4)
    )


def test_a_promote_needs_the_pms_recorded_decision_and_a_rival() -> None:
    bare = _manifest("promote", 2, "pass")
    assert "promote_decision" in str(readiness_call(bare, _CONTRACT, "pass", (1, 2), 4))
    decided = _manifest(
        "promote", 2, "pass", promote_decision={"q": "Q3", "chosen_n": 1, "why": "w"}
    )
    called = readiness_call(decided, _CONTRACT, "pass", (1, 2), 4)
    assert isinstance(called, ReadinessCall) and called.recommend == "promote" and called.n == 1
    assert "never promoted before its rival" in str(
        readiness_call(decided, _CONTRACT, "pass", (1,), 4)
    )


def test_a_report_without_a_manifest_is_refused_by_name() -> None:
    assert "no `## manifest`" in str(readiness_manifest("# Readiness\n"))
    assert "not valid json" in str(readiness_manifest("## manifest\n```json\n{oops\n```\n"))


def _facts(**changes: object) -> ReadinessFacts:
    base = {
        "promoted_prd_present": False, "unanswered_blocking": 0, "prd_candidates": (1,),
        "rounds_used": 1, "max_rounds": 3, "visits": 3, "visit_cap": 36,
    }  # fmt: skip
    return ReadinessFacts.model_validate({**base, **changes})


def _route(facts: ReadinessFacts, outcome: str, recommend: str, n: int | None = None) -> set[str]:
    options = offered_options(
        DecisionPointType.ROUTE_OUTCOME, facts, 4,
        readiness_outcome=outcome, recommend=recommend, recommend_n=n,
    )  # fmt: skip
    return {o.option_id for o in options}


def test_a_pass_routes_to_the_rival_or_the_pms_chosen_promote() -> None:
    assert _route(_facts(), "pass", "rival", 2) == {"rival-shape", "escalate"}
    two = _facts(prd_candidates=(1, 2), red_team_done=True)
    assert _route(two, "pass", "promote", 1) == {"promote n=1", "escalate"}
    assert _route(_facts(), "findings", "revise") == {"revise", "escalate"}
    assert _route(_facts(unanswered_blocking=2), "needs-input", "answer") == {"answer", "escalate"}


def test_the_question_log_is_read_in_rc6s_literal_shape_and_answered_one_line_at_a_time() -> None:
    text = (_FIXTURES / "questions.md").read_text()
    read = read_questions(text)
    assert not isinstance(read, str)
    assert [q.qid for q in read] == ["Q1", "Q2"] and read[1].applies_to == "1, 2"
    emptied = text.replace(read[0].answer, "", 1)
    again = read_questions(emptied)
    assert not isinstance(again, str) and again[0].is_unanswered_blocker
    answered = answer_question(emptied, "Q1", "B — the PM's choice. Why: reason")
    assert answered is not None and answered.count("\n") == emptied.count("\n")
    assert answer_question(answered, "Q1", "A") is None  # already answered


def test_the_step_text_keeps_answers_for_the_pm_and_the_outline_until_promote() -> None:
    assert "EMPTY `answer`" in READINESS_MANIFEST_GUIDE
    assert "never skips the red team" in READINESS_MANIFEST_GUIDE
    guide = question_record_guide(_CONTRACT, "docs/readiness/INIT-X/questions.md")
    assert "## Q1 of <total>" in guide and "- applies-to:" in guide and "never you" in guide
    note = outline_dropped_note(_CONTRACT)
    assert note is not None and "close.drop promote: [outline]" in note
    assert not outline_dropped(_CONTRACT, {"write-prd": 3}, promoted=False)
    assert outline_dropped(_CONTRACT, {"write-prd": 3}, promoted=True)
