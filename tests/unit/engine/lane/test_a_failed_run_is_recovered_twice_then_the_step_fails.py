"""A run that fails is recovered inside the step: woken again, then its session reset; past that
the step ends as a failed run. When the window passes, runs that all failed end the step as a
failed run, and otherwise the agent stalled. A failed run cannot be produced on demand live, so
the rules are tested here as pure functions."""

from datetime import UTC, datetime, timedelta

import pytest

from src.business_services.lane.step_service import recovery_note
from src.engine.lane.run_rules import (
    RECOVERY_LEVELS,
    end_at_window,
    gave_up_reason,
    latest_run,
    recovery_for,
)
from src.models.lane_models import StepEndType
from src.models.paperclip_models import PaperclipRunRecord, RunStatusType

pytestmark = pytest.mark.req("REQ-23")

_T0 = datetime(2026, 12, 7, tzinfo=UTC)


def _run(run_id: str, status: RunStatusType, minutes: int) -> PaperclipRunRecord:
    return PaperclipRunRecord(
        run_id=run_id, agent_id="a1", status=status, created_at=_T0 + timedelta(minutes=minutes)
    )


def test_the_newest_run_is_by_creation_time() -> None:
    runs = [_run("r1", RunStatusType.FAILED, 1), _run("r2", RunStatusType.SUCCEEDED, 5)]
    newest = latest_run(list(reversed(runs)))
    assert newest is not None and newest.run_id == "r2"
    assert latest_run([]) is None


def test_a_failed_run_is_woken_then_reset_then_the_step_gives_up() -> None:
    recovered: set[str] = set()
    levels: list[int] = []
    runs: list[PaperclipRunRecord] = []
    for n in range(RECOVERY_LEVELS + 1):
        runs.append(_run(f"r{n}", RunStatusType.FAILED, n))
        recovery = recovery_for(runs, frozenset(recovered))
        assert recovery is not None and recovery.run_id == f"r{n}"
        recovered.add(recovery.run_id)
        levels.append(recovery.level)
        if recovery.gives_up:
            assert gave_up_reason(recovery) == (
                f"the agent's runs kept failing after {RECOVERY_LEVELS} recoveries (last: failed)"
            )
    assert levels == [1, 2, 3]
    assert "Carry on with the step" in recovery_note(1, "failed")
    assert "session for it has been reset" in recovery_note(2, "failed")


def test_a_recovered_run_is_not_recovered_twice_and_its_next_run_is_awaited() -> None:
    runs = [_run("r1", RunStatusType.TIMED_OUT, 1)]
    assert recovery_for(runs, frozenset({"r1"})) is None


def test_no_recovery_while_a_run_is_going_or_after_one_succeeded() -> None:
    going = [_run("r1", RunStatusType.FAILED, 1), _run("r2", RunStatusType.RUNNING, 2)]
    assert recovery_for(going, frozenset()) is None
    succeeded = [_run("r1", RunStatusType.FAILED, 1), _run("r2", RunStatusType.SUCCEEDED, 2)]
    assert recovery_for(succeeded, frozenset()) is None
    assert recovery_for([], frozenset()) is None


def test_runs_that_all_failed_end_the_step_as_a_failed_run_when_the_window_passes() -> None:
    runs = [_run("r1", RunStatusType.FAILED, 1), _run("r2", RunStatusType.INTERRUPTED, 2)]
    end, detail = end_at_window(runs)
    assert end is StepEndType.RUN_FAILED
    assert "2 run(s) failed and none succeeded in the step window" in detail


def test_a_window_that_passes_without_failed_runs_or_after_a_success_is_a_stall() -> None:
    assert end_at_window([])[0] is StepEndType.STALLED
    mixed = [_run("r1", RunStatusType.FAILED, 1), _run("r2", RunStatusType.SUCCEEDED, 2)]
    assert end_at_window(mixed) == (
        StepEndType.STALLED,
        "the agent did not finish in the step window",
    )
