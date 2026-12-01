"""An assignment is explained by the ledger or it is not; a step that never starts is stalled."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.engine.workflows.assignment_rules import is_stalled, step_of, unexplained_cause
from src.models.assignment_watch_models import MIN_STALL_SECONDS, RecordedAssignment, StallPolicy
from src.models.paperclip_models import (
    IssueStatusType,
    PaperclipIssue,
    PaperclipRunRecord,
    RunStatusType,
)

pytestmark = pytest.mark.req("REQ-21")

ITEM = uuid4()
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
POLICY = StallPolicy(after=timedelta(minutes=10))


def _issue(
    assignee: str | None = "agent-a",
    description: str | None = f"Work item: {ITEM}\nStep: write-spec visit 1 (role tech-lead)\n",
    status: IssueStatusType = IssueStatusType.TODO,
) -> PaperclipIssue:
    return PaperclipIssue(
        id="issue-1", title="t", description=description, status=status, assignee_agent_id=assignee
    )


def _recorded(agent: str = "agent-a", age: timedelta = timedelta(hours=1)) -> RecordedAssignment:
    return RecordedAssignment(step=f"{ITEM}:write-spec:1", agent_id=agent, recorded_at=NOW - age)


def _run(status: RunStatusType, issue: str = "issue-1") -> PaperclipRunRecord:
    return PaperclipRunRecord(id="run-1", agent_id="agent-a", issue_id=issue, status=status)


def test_the_step_is_read_from_the_description_and_nothing_else_names_one() -> None:
    assert step_of(_issue()) == f"{ITEM}:write-spec:1"
    assert step_of(_issue(description="Please look at this")) is None
    assert step_of(_issue(description=None)) is None


def test_an_assignment_the_ledger_recorded_is_explained() -> None:
    assert unexplained_cause(_issue(), _recorded()) is None
    assert unexplained_cause(_issue(assignee=None), None) is None


def test_a_wrong_agent_an_unknown_issue_and_a_missing_entry_are_each_named() -> None:
    assert "ledger assigned" in str(unexplained_cause(_issue(assignee="agent-b"), _recorded()))
    assert "not one of Mandate's steps" in str(unexplained_cause(_issue(description=""), None))
    assert "no assignment" in str(unexplained_cause(_issue(), None))


def test_a_step_without_a_started_run_after_the_policy_time_is_stalled() -> None:
    assert is_stalled(_issue(), _recorded(), [], NOW, POLICY)
    assert is_stalled(_issue(), _recorded(), [_run(RunStatusType.QUEUED)], NOW, POLICY)
    assert is_stalled(_issue(), _recorded(), [_run(RunStatusType.RUNNING, "other")], NOW, POLICY)


def test_a_step_that_started_is_too_young_or_is_over_is_not_stalled() -> None:
    assert not is_stalled(_issue(), _recorded(), [_run(RunStatusType.RUNNING)], NOW, POLICY)
    assert not is_stalled(_issue(), _recorded(age=timedelta(minutes=9)), [], NOW, POLICY)
    assert not is_stalled(_issue(status=IssueStatusType.DONE), _recorded(), [], NOW, POLICY)


def test_the_stall_policy_has_a_minimum() -> None:
    StallPolicy(after=timedelta(seconds=MIN_STALL_SECONDS))
    with pytest.raises(ValidationError, match="at least"):
        StallPolicy(after=timedelta(seconds=MIN_STALL_SECONDS - 1))
