"""An assignment is explained by the ledger or it is not; a step that never starts is stalled."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.engine.workflows.assignment_rules import (
    assignment_changes,
    current_assignee_cause,
    LISTED_DESCRIPTION_CHARS,
    is_stalled,
    step_description,
    step_of,
    unexplained_cause,
)
from src.models.assignment_watch_models import (
    MIN_STALL_SECONDS,
    AssignmentChange,
    RecordedAssignment,
    StallPolicy,
)
from src.models.paperclip_models import (
    IssueStatusType,
    PaperclipActivity,
    PaperclipIssue,
    PaperclipRunRecord,
    RunStatusType,
)

pytestmark = pytest.mark.req("REQ-21")

ITEM = uuid4()
STEP = f"{ITEM}:write-spec:1"
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
POLICY = StallPolicy(after=timedelta(minutes=10))
OWN = "mandate"


def _issue(
    description: str | None = f"Work item: {ITEM}\nStep: write-spec visit 1 (role tech-lead)\n",
    status: IssueStatusType = IssueStatusType.TODO,
) -> PaperclipIssue:
    return PaperclipIssue(
        id="issue-1", title="t", description=description, status=status, assignee_agent_id="a"
    )


def _change(agent: str = "a", actor: str = OWN, kind: str = "agent") -> AssignmentChange:
    return AssignmentChange(id="c1", agent_id=agent, actor_type=kind, actor_id=actor)


def _recorded(
    agent: str = "a", issue: str = "issue-1", age: timedelta = timedelta(hours=1)
) -> RecordedAssignment:
    return RecordedAssignment(step=STEP, agent_id=agent, issue_id=issue, recorded_at=NOW - age)


def _run(started: bool, agent: str = "a") -> PaperclipRunRecord:
    return PaperclipRunRecord(
        run_id="r",
        agent_id=agent,
        status=RunStatusType.RUNNING if started else RunStatusType.CANCELLED,
        started_at=NOW if started else None,
    )


def _entry(
    entry_id: str, action: str, details: dict[str, object], second: int
) -> PaperclipActivity:
    return PaperclipActivity(
        id=entry_id,
        actor_type="user",
        actor_id="u",
        action=action,
        details=details,
        created_at=NOW + timedelta(seconds=second),
    )


def test_the_step_is_read_from_the_description_and_nothing_else_names_one() -> None:
    assert step_of(_issue()) == STEP
    assert step_of(_issue(description="Please look at this")) is None
    assert step_of(_issue(description=None)) is None


def test_every_entry_that_set_an_assignee_is_read_oldest_first() -> None:
    log = [
        _entry("3", "issue.updated", {"changes": {"assigneeAgentId": {"to": "b"}}}, 3),
        _entry("1", "issue.created", {"assigneeAgentId": "a"}, 1),
        _entry("2", "issue.updated", {"changes": {"status": {"to": "done"}}}, 2),
        _entry("4", "issue.continued_from_saved_work", {"assigneeAgentId": "z"}, 4),
    ]

    assert [(c.id, c.agent_id) for c in assignment_changes(log)] == [("1", "a"), ("3", "b")]


def test_an_assignment_by_mandate_that_the_ledger_recorded_with_this_issue_is_explained() -> None:
    assert unexplained_cause("issue-1", _change(), STEP, [_recorded()], OWN) is None


def test_an_assignment_made_by_anyone_else_is_not_explained_even_to_the_recorded_agent() -> None:
    cause = unexplained_cause("issue-1", _change(actor="u", kind="user"), STEP, [_recorded()], OWN)

    assert "assigned by user u" in str(cause)


def test_a_second_issue_with_the_same_description_is_not_explained() -> None:
    cause = unexplained_cause("issue-2", _change(), STEP, [_recorded(issue="issue-1")], OWN)

    assert "issue-2" in str(cause) and "issue-1" in str(cause)


def test_a_wrong_agent_an_unknown_issue_and_a_missing_entry_are_each_named() -> None:
    assert "did not assign" in str(
        unexplained_cause("issue-1", _change("b"), STEP, [_recorded()], OWN)
    )
    assert "not one of Mandate's steps" in str(
        unexplained_cause("issue-1", _change(), None, [], OWN)
    )
    assert "no assignment" in str(unexplained_cause("issue-1", _change(), STEP, [], OWN))


def test_a_step_without_a_started_run_after_the_policy_time_is_stalled() -> None:
    assert is_stalled(_issue(), _recorded(), [], NOW, POLICY)
    assert is_stalled(_issue(), _recorded(), [_run(False)], NOW, POLICY)
    assert is_stalled(_issue(), _recorded(), [_run(True, "other")], NOW, POLICY)


def test_a_step_that_started_is_too_young_or_is_over_is_not_stalled() -> None:
    assert not is_stalled(_issue(), _recorded(), [_run(True)], NOW, POLICY)
    assert not is_stalled(_issue(), _recorded(age=timedelta(minutes=9)), [], NOW, POLICY)
    assert not is_stalled(_issue(status=IssueStatusType.DONE), _recorded(), [], NOW, POLICY)


def test_the_stall_policy_has_a_minimum() -> None:
    StallPolicy(after=timedelta(seconds=MIN_STALL_SECONDS))
    with pytest.raises(ValidationError, match="at least"):
        StallPolicy(after=timedelta(seconds=MIN_STALL_SECONDS - 1))


def test_an_assignee_the_last_assigning_entry_did_not_set_is_not_explained() -> None:
    assert current_assignee_cause(_issue(), [_change("a")]) is None
    assert "last assigning entry" in str(current_assignee_cause(_issue(), [_change("b")]))
    assert "no entry that assigned" in str(current_assignee_cause(_issue(), []))


def test_a_listed_step_issue_is_found_though_the_list_cuts_its_description() -> None:
    # Paperclip's issue list returns only the first LISTED_DESCRIPTION_CHARS of a description; a
    # step's instructions run to thousands of characters, so the step lines must come first.
    instructions = "/write-prd INIT-X-001\n\n" + "Read the brief and the outline. " * 300
    text = step_description(instructions, str(ITEM), "write-spec", 1, "tech-lead")
    assert text.startswith("/write-prd INIT-X-001\n")
    assert len(text) > LISTED_DESCRIPTION_CHARS
    assert step_of(_issue(description=text[:LISTED_DESCRIPTION_CHARS])) == STEP
    assert "Read the brief and the outline." in text
