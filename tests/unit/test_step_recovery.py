"""Recovery of a stuck open step (WCH-02, first part): stuck only when nothing will move it, one
wake, then one escalation to the lane's owner, and never more."""

from datetime import UTC, datetime, timedelta

import pytest

from src.engine.pin.pin_reader import read_pin
from src.engine.routing.recovery_rules import (
    escalation_kind,
    failure_cause,
    next_stage,
    open_questions,
    recovery_action,
    run_pending,
    step_stuck,
    wake_comment,
)
from src.models.initiative_models import RecoveryActionType, StepRecoveryStageType
from src.models.paperclip_models import AgentRun, Issue, IssueStatusType
from src.models.pin_models import Pin
from tests._helpers.pin_content import PIN_COMMIT, PIN_TAG, pin_file

_NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


@pytest.fixture
def pin() -> Pin:
    return read_pin(
        PIN_TAG, PIN_COMMIT, pin_file("workflow.yaml"), pin_file("delivery-contract.yaml")
    )


def _issue(title: str, status: IssueStatusType) -> Issue:
    return Issue(
        id=title,
        company_id="c",
        identifier="MAN-1",
        title=title,
        status=status,
        created_at=_NOW,
    )


def _run(status: str, code: str | None = None, minutes_ago: int = 0) -> AgentRun:
    return AgentRun(
        run_id=f"run-{status}-{minutes_ago}",
        agent_id="a",
        status=status,
        error_code=code,
        created_at=_NOW - timedelta(minutes=minutes_ago),
    )


@pytest.mark.req("WCH-02")
@pytest.mark.parametrize(
    ("status", "questions", "active", "pending", "stuck"),
    [
        (IssueStatusType.BLOCKED, 0, False, False, True),
        (IssueStatusType.IN_PROGRESS, 0, False, False, True),
        (IssueStatusType.TODO, 0, False, False, True),
        (IssueStatusType.BLOCKED, 1, False, False, False),
        (IssueStatusType.IN_PROGRESS, 0, True, False, False),
        (IssueStatusType.BLOCKED, 0, False, True, False),
        (IssueStatusType.DONE, 0, False, False, False),
        (IssueStatusType.CANCELLED, 0, False, False, False),
    ],
)
def test_a_step_is_stuck_only_when_nothing_will_move_it(
    status: IssueStatusType, questions: int, active: bool, pending: bool, stuck: bool
) -> None:
    assert step_stuck(status, questions, active, pending) is stuck


@pytest.mark.req("WCH-02")
def test_one_wake_then_one_escalation_and_nothing_more() -> None:
    stage = StepRecoveryStageType.WATCHING
    seen: list[RecoveryActionType] = []
    for _ in range(4):
        action = recovery_action(True, stage)
        seen.append(action)
        stage = next_stage(stage, action)
    assert seen == [
        RecoveryActionType.WAKE,
        RecoveryActionType.ESCALATE,
        RecoveryActionType.NONE,
        RecoveryActionType.NONE,
    ]
    assert stage is StepRecoveryStageType.ESCALATED


def test_a_moving_step_is_left_alone_at_any_stage() -> None:
    for stage in StepRecoveryStageType:
        assert recovery_action(False, stage) is RecoveryActionType.NONE
        assert next_stage(stage, RecoveryActionType.NONE) is stage


def test_only_the_steps_own_open_questions_count() -> None:
    children = [
        _issue("Question from MAN-1: which shape?", IssueStatusType.TODO),
        _issue("Question from MAN-1: answered", IssueStatusType.DONE),
        _issue("Question from MAN-12: another step's", IssueStatusType.TODO),
        _issue("Watchdog review for MAN-1", IssueStatusType.IN_PROGRESS),
    ]
    assert [q.title for q in open_questions(children, "MAN-1")] == [
        "Question from MAN-1: which shape?"
    ]


def test_a_live_queued_or_retried_run_is_pending() -> None:
    assert run_pending([_run("running")], _NOW)
    assert run_pending([_run("queued")], _NOW)
    retried = _run("failed", "native_session_interrupted").model_copy(
        update={"scheduled_retry_at": _NOW + timedelta(minutes=1)}
    )
    assert run_pending([retried], _NOW)
    lapsed = retried.model_copy(update={"scheduled_retry_at": _NOW - timedelta(minutes=1)})
    assert not run_pending([lapsed, _run("succeeded")], _NOW)


def test_the_cause_names_the_last_failed_run_and_its_error_code() -> None:
    runs = [
        _run("failed", "runner_state_identity_mismatch", minutes_ago=1),
        _run("succeeded", minutes_ago=9),
    ]
    cause = failure_cause(IssueStatusType.BLOCKED, runs)
    assert "run-failed-1" in cause and "runner_state_identity_mismatch" in cause
    assert "blocked" in cause
    assert "run-failed-1" in wake_comment("run-readiness", cause)
    assert "no run" in failure_cause(IssueStatusType.TODO, [])


def test_the_pm_lane_escalates_by_its_escalation_kind(pin: Pin) -> None:
    assert escalation_kind(pin, "pm") == "prd-escalation"
    assert escalation_kind(pin, "spec") == "spec-escalation"
