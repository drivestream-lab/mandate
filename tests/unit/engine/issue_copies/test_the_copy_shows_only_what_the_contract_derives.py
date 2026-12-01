"""Pure rules of the issue copy: a marker found by its first line, v3 labels only."""

import pytest

from datetime import UTC, datetime, timedelta

from src.engine.issue_copies.issue_copy_rules import (
    IssueCopyRefusedError,
    carries_marker,
    choose_copy,
    labels_for,
    marker,
    pending_is_recent,
    require_app_author,
    state_for_node,
    wanted,
)
from src.models.contract_models import WorkflowNodeType
from src.models.issue_copy_models import IssueCopyItem, IssueSnapshot, IssueStateType
from tests.unit.engine.workflows.step_support import contract

pytestmark = pytest.mark.req("REQ-68")

ITEM = IssueCopyItem(
    initiative="INIT-1",
    item_id="TASK-1",
    title="A task",
    kind="initiative",
    attributes=("docs",),
    state=IssueStateType.DONE,
)


def test_labels_are_the_ones_the_contract_derives() -> None:
    held = ITEM.model_copy(update={"gate": "approved", "hold": True})
    assert labels_for(held, contract()) == {"kind/initiative", "attr/docs", "approved", "hold"}


@pytest.mark.parametrize(
    "change",
    [{"kind": "other"}, {"attributes": ("security",)}, {"gate": "spec-lgtm-v2"}],
)
def test_a_label_the_contract_does_not_name_is_refused(change: dict[str, object]) -> None:
    with pytest.raises(IssueCopyRefusedError):
        labels_for(ITEM.model_copy(update=change), contract())


def test_only_the_first_line_is_the_marker_and_the_key_must_match_whole() -> None:
    body = f"{marker('INIT-1/TASK-1')}\nmore"
    assert carries_marker(body, "INIT-1/TASK-1")
    assert not carries_marker(body, "INIT-1/TASK-10")
    assert not carries_marker(f"quote\n{body}", "INIT-1/TASK-1")


def test_a_done_item_is_a_closed_issue() -> None:
    assert not wanted(ITEM, contract()).open


def _issue(number: int, author: str, key: str) -> IssueSnapshot:
    return IssueSnapshot(
        number=number,
        title="t",
        body=f"{marker(key)}\nrest",
        open=True,
        labels=frozenset(),
        author=author,
        url="u",
    )


def test_a_marker_written_by_another_account_is_not_a_copy() -> None:
    assert choose_copy([_issue(1, "someone", "I/T")], "I/T", "app[bot]") is None


def test_another_items_marker_is_not_a_copy() -> None:
    assert choose_copy([_issue(1, "app[bot]", "I/T2")], "I/T", "app[bot]") is None


def test_one_marked_issue_by_the_app_is_the_copy() -> None:
    mine = _issue(2, "app[bot]", "I/T")
    assert choose_copy([_issue(1, "someone", "I/T"), mine], "I/T", "app[bot]") == mine


def test_more_than_one_copy_stops_the_sync() -> None:
    two = [_issue(1, "app[bot]", "I/T"), _issue(2, "app[bot]", "I/T")]
    with pytest.raises(IssueCopyRefusedError, match="more than one"):
        choose_copy(two, "I/T", "app[bot]")


def test_an_issue_of_another_author_is_never_written_to() -> None:
    with pytest.raises(IssueCopyRefusedError):
        require_app_author(_issue(1, "someone", "I/T"), "app[bot]")


def test_state_follows_the_node_the_item_is_at() -> None:
    assert state_for_node(WorkflowNodeType.SKILL) is IssueStateType.IN_PROGRESS
    assert state_for_node(WorkflowNodeType.EXTERNAL_ACTION) is IssueStateType.IN_PROGRESS
    assert state_for_node(WorkflowNodeType.GATE) is IssueStateType.IN_REVIEW
    assert state_for_node(WorkflowNodeType.STOP) is IssueStateType.DONE


def test_a_pending_create_is_recent_only_inside_the_window() -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    assert pending_is_recent(now - timedelta(seconds=30), now, timedelta(minutes=2))
    assert not pending_is_recent(now - timedelta(minutes=3), now, timedelta(minutes=2))


def test_a_copy_with_no_known_kind_has_no_kind_label() -> None:
    assert labels_for(ITEM.model_copy(update={"kind": None}), contract()) == {"attr/docs"}
