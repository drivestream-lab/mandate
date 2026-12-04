"""Paperclip merges a new issue into an open one of the same title (48 hours), so two work items
asking the same question must not share a decision issue title."""

import pytest

from src.business_services.lane.decision_service import decision_title
from src.models.lane_models import DecisionContext, DecisionPointType

pytestmark = pytest.mark.req("REQ-23")


def _ctx(work_item_id: str) -> DecisionContext:
    return DecisionContext(
        work_item_id=work_item_id,
        programme="p",
        node="write-outline",
        visit=1,
        point=DecisionPointType.START_STEP,
        item_issue_id="i",
        decider_agent_id="d",
        head_sha="a" * 40,
        hold_label="hold",
        decider_role="intent-decider",
        stamp_skill="sign-gate",
        skill_version="3.0.0-rc.6",
        kind="initiative",
    )


def test_the_same_question_of_two_work_items_has_two_titles() -> None:
    one = decision_title(_ctx("4f4b2b36-ce68-433b-9a9e-dbc29789c894"), 1)
    two = decision_title(_ctx("7434234b-fef3-494b-8f1e-5aaa9e084dd2"), 1)
    assert one != two
    assert "4f4b2b36-ce68-433b-9a9e-dbc29789c894" in one
    assert decision_title(_ctx("4f4b2b36-ce68-433b-9a9e-dbc29789c894"), 2) != one
