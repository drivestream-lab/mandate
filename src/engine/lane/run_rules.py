"""What Mandate does about an agent's runs on a step issue. Pure: no IO.

A run that fails is recovered inside the step: first the agent is woken again, then its session
is reset. Past that the step ends as a failed run, and the lane re-runs it as a new visit. When
the step window passes, a step whose runs all failed ended as a failed run (Paperclip kept
restarting a run that died); otherwise the agent stalled.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from src.models.lane_models import StepEndType
from src.models.paperclip_models import PaperclipRunRecord, RunStatusType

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


def is_active(runs: list[PaperclipRunRecord]) -> bool:
    return any(r.status in ACTIVE_RUNS for r in runs)


def recovery_for(runs: list[PaperclipRunRecord], recovered: frozenset[str]) -> Recovery | None:
    """The recovery the newest run needs, or None: no run, a run still going, a newest run that
    did not fail, or one already recovered (its next run is awaited)."""
    latest = latest_run(runs)
    if latest is None or is_active(runs) or latest.status not in FAILED_RUNS:
        return None
    if latest.run_id in recovered:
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
