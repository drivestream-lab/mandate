"""A step on a desk (W2-T2) tells the agent to work in the shared checkout the forge prepared, to
leave its handoff there and never to run git; without a desk it keeps the issue documents."""

import pytest

from src.business_services.lane.step_service import DESK_HANDOFF_PATH, instructions_for

pytestmark = pytest.mark.req("REQ-23")


def test_a_desk_step_works_in_the_folder_and_never_runs_git() -> None:
    text = instructions_for(
        "write-outline", "ab-12", "lane/ab-12", "meta", ["brief"], ["docs/outline/ab-12.md"],
        None, desk="/desk/prog/meta",
    )  # fmt: skip
    assert "shared checkout of `meta` (/desk/prog/meta)" in text
    assert "on the item branch `lane/ab-12`" in text
    assert "Do not run git (no checkout, commit or push)" in text
    assert f"your handoff envelope at `{DESK_HANDOFF_PATH}`" in text
    assert "- `docs/outline/ab-12.md`" in text and "document key" not in text


def test_without_a_desk_the_result_is_left_as_issue_documents() -> None:
    text = instructions_for(
        "write-outline", "ab-12", "lane/ab-12", "meta", [], ["docs/outline/ab-12.md"], None
    )
    assert "Leave the result as issue documents" in text and "working folder" not in text
