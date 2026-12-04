"""Journey: policy v0's decision flow on a real Paperclip and Postgres, with a scripted decider.

The notice is a comment of Mandate's agent on the item's issue. With no person in the window the
decider (a real run on a scripted agent, ADR-022) is asked on a decision issue Mandate creates, its
call is checked and a policy decision lands in the ledger. A person's comment after the notice, two
answers that are not calls, and a decider that signs while a blocking question is open (sign is
never offered) each stop short of acting.
"""

from uuid import uuid4

import pytest

from src.business_services.lane.decision_service import POLICY_ROLE, REFUSAL_ROLE, DecisionService
from src.engine.lane.decision_rules import offered_options
from src.business_services.gates.sealed_call_service import SealedCallService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.configs.lane_settings import LaneSettings
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.infra_services.paperclip_service import PaperclipService
from src.models.assignment_watch_models import AssignmentWatchWiring
from src.models.gate_models import GateClassType, RoleBrief
from tests.journeys.sign_a_gate.support import STAMP
from src.infra_services.postgres_service import PostgresService
from src.models.lane_models import (
    DecisionContext,
    DecisionOutcomeType,
    DecisionPointType,
    ReadinessFacts,
)
from src.models.paperclip_models import NewIssue, NewLabel
from src.models.signoff_models import MANDATE_ACTOR
from tests.journeys.decide_for_a_human.conftest import decider
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = pytest.mark.req("REQ-23")

_HEAD = "a" * 40


def _facts(**changes: object) -> ReadinessFacts:
    base = {
        "promoted_prd_present": True,
        "unanswered_blocking": 0,
        "prd_candidates": (1, 2),
        "rounds_used": 1,
        "max_rounds": 3,
        "red_team_done": True,
        "visits": 4,
        "visit_cap": 36,
    }
    return ReadinessFacts.model_validate({**base, **changes})


async def _context(
    paperclip: PaperclipService, agent_id: str, point: DecisionPointType, node: str
) -> DecisionContext:
    item = str(uuid4())
    run = await paperclip.open_run(item, "item")
    issue = await paperclip.create_issue(
        run, item, "item", NewIssue(title="Work item", description=item)
    )
    return DecisionContext(
        work_item_id=item,
        programme="mandate-sandbox",
        node=node,
        visit=1,
        point=point,
        item_issue_id=issue.id,
        decider_agent_id=agent_id,
        head_sha=_HEAD,
        hold_label="hold",
        decider_role="intent-decider",
        stamp_skill="sign-gate",
        skill_version="3.0.0-rc.6",
        kind="initiative",
    )


async def test_with_no_person_in_the_window_the_decider_decides_and_it_is_recorded(
    decisions: DecisionService,
    paperclip: PaperclipService,
    postgres: PostgresService,
    desk: AgentDesk,
) -> None:
    agent = decider(desk, "first")
    ctx = await _context(paperclip, agent, DecisionPointType.AUTHORISE_ACTION, "prd-pr-action")
    notice = await decisions.post_notice(
        ctx, "Next: prd-pr-action. Proceeding in 6s unless you intervene."
    )
    state = await decisions.human_state(ctx, notice)
    assert not state.human_commented and not state.held

    facts = _facts()
    options = offered_options(ctx.point, facts, 4)
    outcome = await decisions.decide(ctx, facts, options, "Authorise the pull request", "Authorise")
    assert outcome.kind is DecisionOutcomeType.ACTED and outcome.option == "proceed"
    assert outcome.decision_issue_id is not None
    body = (await paperclip.get_issue(outcome.decision_issue_id)).description or ""
    assert "Answer only with the JSON below; run no skill." in body
    assert "run the skill" not in body.lower()

    services = Services(postgres)
    records = await services.ledger.decision_records(
        agent, f"{POLICY_ROLE}:prd-pr-action", f"{ctx.work_item_id}:prd-pr-action:1:1"
    )
    assert len(records) == 1 and records[0].choice == "proceed"
    assert {o.option_id for o in records[0].options_offered} == {"proceed", "escalate"}
    assert any(e.kind == "facts" for e in records[0].evidence)


async def test_a_comment_from_a_person_after_the_notice_is_seen_and_the_notice_is_not_posted_twice(
    decisions: DecisionService, paperclip: PaperclipService, desk: AgentDesk
) -> None:
    agent = decider(desk, "first")
    ctx = await _context(paperclip, agent, DecisionPointType.START_STEP, "run-readiness")
    notice = await decisions.post_notice(ctx, "Next: run-readiness.")
    # An agent's comment never counts; only a person's does.
    assert not (await decisions.human_state(ctx, notice)).human_commented
    desk.comment(ctx.item_issue_id, "Wait, I want to look at this first.")
    state = await decisions.human_state(ctx, notice)
    assert state.human_commented
    # The notice is not posted twice on a resume.
    again = await decisions.post_notice(ctx, "Next: run-readiness.")
    assert again.comment_id == notice.comment_id


async def test_two_answers_that_are_not_calls_are_call_invalid_and_nothing_is_decided(
    decisions: DecisionService,
    paperclip: PaperclipService,
    postgres: PostgresService,
    desk: AgentDesk,
) -> None:
    agent = decider(desk, "garbage")
    ctx = await _context(paperclip, agent, DecisionPointType.AUTHORISE_ACTION, "prd-pr-action")
    facts = _facts()
    options = offered_options(ctx.point, facts, 4)
    outcome = await decisions.decide(ctx, facts, options, "Authorise the pull request", "Authorise")
    assert outcome.kind is DecisionOutcomeType.REFUSED and outcome.refusal == "call-invalid"
    services = Services(postgres)
    assert await services.decisions_by(agent) == 0
    refusals = await services.ledger.decision_records(
        MANDATE_ACTOR, REFUSAL_ROLE, f"{ctx.work_item_id}:prd-pr-action:1:1"
    )
    assert [r.choice for r in refusals] == ["call-invalid"]


async def test_sign_is_never_offered_with_a_blocking_question_so_a_decider_that_signs_is_refused(
    decisions: DecisionService, paperclip: PaperclipService, desk: AgentDesk
) -> None:
    agent = decider(desk, "sign")
    ctx = await _context(paperclip, agent, DecisionPointType.SIGN_GATE, "prd")
    facts = _facts(unanswered_blocking=1)
    options = offered_options(ctx.point, facts, 4)
    assert "sign" not in {o.option_id for o in options}
    outcome = await decisions.decide(ctx, facts, options, "Sign the PRD gate", "Sign the PRD gate")
    assert outcome.kind is DecisionOutcomeType.REFUSED and outcome.refusal == "call-invalid"


async def test_the_hold_label_on_the_item_is_seen_and_the_label_is_made_once(
    decisions: DecisionService, paperclip: PaperclipService, desk: AgentDesk
) -> None:
    agent = decider(desk, "first")
    ctx = await _context(paperclip, agent, DecisionPointType.START_STEP, "write-prd")
    notice = await decisions.post_notice(ctx, "Next: write-prd.")
    assert not (await decisions.human_state(ctx, notice)).held
    run = await paperclip.open_run(ctx.work_item_id, "label")
    label = await paperclip.ensure_label(
        run, ctx.work_item_id, "label", NewLabel(name="hold", color="#D73A4A")
    )
    again = await paperclip.ensure_label(
        run, ctx.work_item_id, "label", NewLabel(name="hold", color="#D73A4A")
    )
    assert again.id == label.id
    desk.label(ctx.item_issue_id, [label.id])
    assert (await decisions.human_state(ctx, notice)).held


async def test_a_gate_call_with_a_stamp_that_is_not_allowed_signs_nothing(
    decisions: DecisionService, paperclip: PaperclipService, desk: AgentDesk
) -> None:
    wrong = await _context(paperclip, decider(desk, "sign"), DecisionPointType.SIGN_GATE, "prd")
    options = offered_options(wrong.point, _facts(), 4)
    assert "sign" in {o.option_id for o in options}
    refused = await decisions.decide(wrong, _facts(), options, "Sign", "Sign", stamp_check=True)
    assert refused.kind is DecisionOutcomeType.REFUSED and "stamp differs" in refused.reason

    right = await _context(paperclip, decider(desk, "sign_ok"), DecisionPointType.SIGN_GATE, "prd")
    signed = await decisions.decide(right, _facts(), options, "Sign", "Sign", stamp_check=True)
    assert signed.kind is DecisionOutcomeType.ACTED and signed.option == "sign"


async def test_two_work_items_asking_the_same_question_each_get_their_own_decision_issue(
    paperclip: PaperclipService, desk: AgentDesk, postgres: PostgresService
) -> None:
    """Paperclip merges a create into an open issue of the same title; the decision issue's title
    names its work item, so a second item is never handed the first one's issue (the live walk
    waited for an answer on another item's issue)."""
    agent = decider(desk, "first")
    desk.stop_waking(agent)  # it never answers, so the first decision issue stays open
    repository = LedgerRepository()
    ledger = LedgerAppendService(postgres, repository)
    service = DecisionService(
        paperclip,
        ledger,
        SealedCallService(postgres, ledger, repository),
        AssignmentWatchWiring(stamp=STAMP, holders=frozenset()),
        LaneSettings(human_window_seconds=1, answer_timeout_seconds=2, poll_seconds=1.0),
    )
    facts = _facts()
    options = offered_options(DecisionPointType.START_STEP, facts, 4)
    brief = RoleBrief(
        gate_class=GateClassType.INTENT,
        title="Start",
        what_is_decided="Whether to start write-outline",
        options=options,
        head_sha=_HEAD,
        evidence=(),
        after_signoff="Mandate carries it out.",
    )
    first = await _context(paperclip, agent, DecisionPointType.START_STEP, "write-outline")
    second = await _context(paperclip, agent, DecisionPointType.START_STEP, "write-outline")
    one, _ = await service.ask_once(first, facts, brief, 1)
    two, _ = await service.ask_once(second, facts, brief, 1)
    assert one != two
    mine = await paperclip.get_issue(two)
    assert second.work_item_id in (mine.description or "")
