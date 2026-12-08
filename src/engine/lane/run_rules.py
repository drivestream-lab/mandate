"""What Mandate does about an agent's runs on a step issue. Pure: no IO.

A run that fails is recovered inside the step: first the agent is woken again, then its session
is reset. Past that the step ends as a failed run, and the lane re-runs it as a new visit. When
the step window passes, a step whose runs all failed ended as a failed run (Paperclip kept
restarting a run that died); otherwise the agent stalled.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from src.engine.lane.turn_rules import comment_of_this_turn
from src.models.lane_models import StepEndType
from src.models.paperclip_models import PaperclipComment, PaperclipRunRecord, RunStatusType

FAILED_RUNS = frozenset(
    {
        RunStatusType.FAILED,
        RunStatusType.TIMED_OUT,
        RunStatusType.CANCELLED,
        RunStatusType.INTERRUPTED,
    }
)
ACTIVE_RUNS = frozenset(
    {RunStatusType.QUEUED, RunStatusType.RUNNING, RunStatusType.SCHEDULED_RETRY}
)
NO_RESULT_CODE = "native_finalization_missing"
"""How Paperclip names a run whose session stopped in chat with no completion result: the way an
agent that asked a question and waits ends its turn. Not a crash."""
RECOVERY_LEVELS = 2
"""Recoveries of a failed run inside one step: wake again, then a fresh session."""


@dataclass(frozen=True)
class Recovery:
    """What to do about the newest run, which failed and has not been recovered yet."""

    run_id: str
    level: int
    """1: wake the agent again; 2: also reset its session. Above RECOVERY_LEVELS: give up."""
    status: RunStatusType

    @property
    def gives_up(self) -> bool:
        return self.level > RECOVERY_LEVELS


def latest_run(runs: list[PaperclipRunRecord]) -> PaperclipRunRecord | None:
    """The newest run: by creation time, else Paperclip's own order (it lists newest first)."""
    if not runs:
        return None
    made = [r for r in runs if r.created_at is not None]
    if made:
        return max(made, key=lambda r: r.created_at or datetime.min.replace(tzinfo=UTC))
    return runs[0]


def still_going(run: PaperclipRunRecord) -> bool:
    """Whether the run may still change: queued or running, or marked failed by Paperclip while it
    has started and not finished (Paperclip re-wakes a run whose session returned no result, so
    its failure is not final until it has a finish time)."""
    return run.status in ACTIVE_RUNS or (
        run.status is RunStatusType.FAILED
        and run.started_at is not None
        and run.finished_at is None
    )


def is_active(runs: list[PaperclipRunRecord]) -> bool:
    return any(still_going(r) for r in runs)


def run_summary(runs: Sequence[PaperclipRunRecord]) -> str:
    """The runs as one log line: id, status, error code, creation and finish time of each."""
    return "; ".join(
        f"{r.run_id[:8]} {r.status.value} code={r.error_code} created={r.created_at} "
        f"finished={r.finished_at}"
        for r in runs
    )


def newest_creation(runs: Sequence[PaperclipRunRecord]) -> datetime | None:
    """When the newest run was created: the mark a recovery is made against."""
    made = [r.created_at for r in runs if r.created_at is not None]
    return max(made, default=None)


def ended_without_result(run: PaperclipRunRecord) -> bool:
    """Whether Paperclip ended the run as failed only because the session returned no result."""
    return run.status is RunStatusType.FAILED and (
        run.error_code == NO_RESULT_CODE or NO_RESULT_CODE in (run.error or "")
    )


def turn_ending_runs(
    runs: Sequence[PaperclipRunRecord], comments: Sequence[PaperclipComment], asker: str
) -> list[PaperclipRunRecord]:
    """The runs that ended a turn of the asker: a succeeded run, or a run Paperclip failed for
    returning no result in which the asker posted a comment. Such a run is a turn end to be read,
    not a failed run; a failed run that posted nothing stays failed."""
    return [
        r
        for r in runs
        if r.status is RunStatusType.SUCCEEDED
        or (
            ended_without_result(r)
            and comment_of_this_turn(comments, asker, r.started_at) is not None
        )
    ]


def recovery_for(
    runs: list[PaperclipRunRecord],
    recovered: frozenset[str],
    turn_ends: frozenset[str] = frozenset(),
    since: datetime | None = None,
) -> Recovery | None:
    """The recovery the newest run needs, or None: no run, a run still going, a newest run that
    did not fail or ended a turn (`turn_ends`), or one already recovered (its next run is
    awaited). A failed run created at or before `since` (the newest run when the last recovery
    was made) is an old run the recovery already answered, whatever its id: the step waits for a
    newer run, and gives up only when a newer run fails too."""
    latest = latest_run(runs)
    if latest is None or is_active(runs) or latest.status not in FAILED_RUNS:
        return None
    if since is not None and latest.created_at is not None and latest.created_at <= since:
        return None
    if latest.run_id in recovered or latest.run_id in turn_ends:
        return None
    return Recovery(run_id=latest.run_id, level=len(recovered) + 1, status=latest.status)


def gave_up_reason(recovery: Recovery) -> str:
    return (
        f"the agent's runs kept failing after {RECOVERY_LEVELS} recoveries "
        f"(last: {recovery.status.value})"
    )


def end_at_window(runs: list[PaperclipRunRecord]) -> tuple[StepEndType, str]:
    """How a step ends when its window passes: a failed run when runs failed and none succeeded,
    so the hop is retried and counted; otherwise the agent stalled."""
    failed = [r for r in runs if r.status in FAILED_RUNS]
    if failed and not any(r.status is RunStatusType.SUCCEEDED for r in runs):
        return (
            StepEndType.RUN_FAILED,
            f"{len(failed)} run(s) failed and none succeeded in the step window "
            f"(last: {failed[-1].status.value})",
        )
    return StepEndType.STALLED, "the agent did not finish in the step window"
