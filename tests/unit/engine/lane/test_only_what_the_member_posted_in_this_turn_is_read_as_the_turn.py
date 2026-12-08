"""An answered question is never read as a new question (design 5.1): the turn is the member's
last comment created at or after the run that just ended began."""

from datetime import UTC, datetime, timedelta

import pytest

from src.engine.lane.step_route_rules import classify_turn
from src.engine.lane.turn_rules import comment_of_this_turn
from src.models.step_route_models import TurnClassType
from src.models.paperclip_models import PaperclipComment

pytestmark = pytest.mark.req("REQ-23")

_T0 = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
_QUESTION = "## Q1 of 1\n\nWhich?\n\n**Decision:** pick one\n"


def _comment(cid: str, body: str, at: datetime | None, agent: str = "a1") -> PaperclipComment:
    return PaperclipComment(id=cid, issue_id="i", body=body, author_agent_id=agent, created_at=at)


def test_an_answered_question_then_a_paper_with_no_new_comment_is_a_step_end() -> None:
    old = _comment("c1", _QUESTION, _T0)
    began = _T0 + timedelta(minutes=5)  # the run after the answer
    assert comment_of_this_turn([old], "a1", began) is None
    assert classify_turn(None) is TurnClassType.STEP_END


def test_a_new_question_in_the_turn_is_a_question() -> None:
    began = _T0 + timedelta(minutes=5)
    old = _comment("c1", _QUESTION, _T0)
    new = _comment("c2", _QUESTION, began + timedelta(seconds=30))
    picked = comment_of_this_turn([old, new], "a1", began)
    assert picked is not None and picked.id == "c2"
    assert classify_turn(picked.body) is TurnClassType.QUESTION


def test_another_authors_comment_and_a_comment_without_a_time_are_not_the_turn() -> None:
    began = _T0
    others = [_comment("c1", _QUESTION, _T0, agent="a2"), _comment("c2", _QUESTION, None)]
    assert comment_of_this_turn(others, "a1", began) is None
    assert comment_of_this_turn([_comment("c3", "x", _T0)], "a1", None) is None
