"""Pure rules of the issue copy: a marker found by its first line, v3 labels only."""

import pytest

from src.engine.issue_copies.issue_copy_rules import (
    IssueCopyRefusedError,
    carries_marker,
    labels_for,
    marker,
    wanted,
)
from src.models.issue_copy_models import IssueCopyItem, IssueStateType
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
