"""A run Paperclip fails for returning no result, after the member posted its question in chat,
is a turn end to be read, not a failed run to recover. A failed run that posted nothing stays
failed; a succeeded run is unchanged."""

from datetime import UTC, datetime, timedelta

import pytest

from src.engine.lane.run_rules import NO_RESULT_CODE, recovery_for, turn_ending_runs
from src.engine.lane.step_route_rules import classify_turn
from src.engine.lane.turn_rules import comment_of_this_turn
from src.models.step_route_models import TurnClassType
from src.models.paperclip_models import PaperclipComment, PaperclipRunRecord, RunStatusType

pytestmark = pytest.mark.req("REQ-23")

_T0 = datetime(2026, 12, 8, 11, 40, tzinfo=UTC)
_QUESTION = "## Q1 of 1\\n\\n**Decision:** which scope?\\n\\nReply A or B.".replace("\\n", "\n")


def _run(status: RunStatusType, code: str | None = None) -> PaperclipRunRecord:
    return PaperclipRunRecord(
        run_id="r1", agent_id="pm", status=status, started_at=_T0, created_at=_T0, error_code=code
    )


def _comment(body: str, minutes: int = 1) -> PaperclipComment:
    return PaperclipComment(
        id="c1",
        issue_id="i1",
        body=body,
        author_agent_id="pm",
        created_at=_T0 + timedelta(minutes=minutes),
    )


def test_a_no_result_failure_with_a_comment_is_a_turn_end_and_the_question_is_read() -> None:
    run = _run(RunStatusType.FAILED, NO_RESULT_CODE)
    comments = [_comment(_QUESTION)]
    ends = turn_ending_runs([run], comments, "pm")
    assert ends == [run]
    assert recovery_for([run], frozenset(), frozenset(r.run_id for r in ends)) is None
    last = comment_of_this_turn(comments, "pm", run.started_at)
    assert classify_turn(last.body if last else None) is TurnClassType.QUESTION


def test_the_code_may_come_in_the_error_text() -> None:
    run = PaperclipRunRecord(
        run_id="r1",
        agent_id="pm",
        status=RunStatusType.FAILED,
        started_at=_T0,
        error=f"{NO_RESULT_CODE}: session returned no semantic result",
    )
    assert turn_ending_runs([run], [_comment("x")], "pm") == [run]


def test_a_failed_run_with_no_comment_in_the_turn_stays_failed() -> None:
    run = _run(RunStatusType.FAILED, NO_RESULT_CODE)
    assert turn_ending_runs([run], [], "pm") == []
    assert turn_ending_runs([run], [_comment("old", minutes=-5)], "pm") == []
    recovery = recovery_for([run], frozenset())
    assert recovery is not None and recovery.level == 1


def test_another_failure_with_a_comment_stays_failed() -> None:
    assert (
        turn_ending_runs([_run(RunStatusType.FAILED, "adapter_crash")], [_comment("x")], "pm") == []
    )


def test_a_succeeded_run_is_a_turn_end_as_before() -> None:
    run = _run(RunStatusType.SUCCEEDED)
    assert turn_ending_runs([run], [], "pm") == [run]
