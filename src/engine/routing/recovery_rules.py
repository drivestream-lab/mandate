"""Recovery of a stuck open step (WCH-02, the first part of G5-06). Pure.

A step is stuck when nothing will move it: it is not closed, no run of it is live, queued or
due for Paperclip's own retry, and it waits on no open question. Its first bounded wait ends in
one wake of its assignee; a second ends in an escalation to the lane's owner. Mandate never
accepts work and never closes a step on a timeout.
"""

from datetime import datetime

from src.engine.handoff.ask_rules import QUESTION_PREFIX
from src.engine.pin.pin_routes import PinRouteError
from src.models.initiative_models import RecoveryActionType, StepRecoveryStageType
from src.models.paperclip_models import AgentRun, Issue, IssueStatusType
from src.models.pin_models import Pin

_CLOSED = (IssueStatusType.DONE, IssueStatusType.CANCELLED)
_LIVE_RUN = ("queued", "running")
_ENDED_BADLY = ("failed", "cancelled", "timed_out")


def open_questions(children: list[Issue], asking_identifier: str) -> list[Issue]:
    """The step's questions (asked through `ask`) that are not answered yet."""
    prefix = f"{QUESTION_PREFIX}{asking_identifier}:"
    return [c for c in children if c.title.startswith(prefix) and c.status not in _CLOSED]


def run_pending(runs: list[AgentRun], now: datetime) -> bool:
    """Whether a run of the step is live or queued, or Paperclip will retry one."""
    for run in runs:
        if run.status in _LIVE_RUN:
            return True
        if run.scheduled_retry_at is not None and run.scheduled_retry_at > now:
            return True
    return False


def step_stuck(
    status: IssueStatusType, open_question_count: int, active_run: bool, pending: bool
) -> bool:
    """Nothing will move the step: not closed, no live, queued or retried run, no open question."""
    if status in _CLOSED:
        return False
    if active_run or pending:
        return False
    return open_question_count == 0


def recovery_action(stuck: bool, stage: StepRecoveryStageType) -> RecoveryActionType:
    """One wake, then one escalation; nothing more, and nothing for a step that is moving."""
    if not stuck:
        return RecoveryActionType.NONE
    if stage is StepRecoveryStageType.WATCHING:
        return RecoveryActionType.WAKE
    if stage is StepRecoveryStageType.WOKEN:
        return RecoveryActionType.ESCALATE
    return RecoveryActionType.NONE


def next_stage(stage: StepRecoveryStageType, action: RecoveryActionType) -> StepRecoveryStageType:
    if action is RecoveryActionType.WAKE:
        return StepRecoveryStageType.WOKEN
    if action is RecoveryActionType.ESCALATE:
        return StepRecoveryStageType.ESCALATED
    return stage


def failure_cause(status: IssueStatusType, runs: list[AgentRun]) -> str:
    """Why the step is stuck, naming the last run that ended badly (its id and error code)."""
    ordered = sorted(
        runs, key=lambda r: r.created_at.timestamp() if r.created_at else 0.0, reverse=True
    )
    last = ordered[0] if ordered else None
    if last is not None and last.status in _ENDED_BADLY:
        return (
            f"the step is {status.value} and nothing is working it: its last run {last.run_id} "
            f"ended {last.status} ({last.error_code or 'no error code'})"
        )
    if last is not None:
        return (
            f"the step is {status.value} and nothing is working it: its last run {last.run_id} "
            f"ended {last.status}, with no handoff and no open question"
        )
    return f"the step is {status.value} and no run has worked it"


def wake_comment(node_id: str, cause: str) -> str:
    return (
        f"Mandate is waking this step ({node_id}) once: {cause}. Pick it up where it stands: "
        "finish the step's work and hand it off, or block it on a question through `ask`, or "
        "block it and say plainly what blocks you."
    )


def escalation_kind(pin: Pin, lane: str) -> str:
    """The lane's escalation decision kind in the contract (for the pm lane, prd-escalation)."""
    kinds = sorted(
        name
        for name, kind in pin.contract.decision_kinds.items()
        if kind.lane == lane and name.endswith("-escalation")
    )
    if len(kinds) != 1:
        raise PinRouteError(f"lane {lane} has {len(kinds)} escalation decision kinds: {kinds}")
    return kinds[0]


def escalation_title(identifier: str, node_id: str) -> str:
    return f"Stuck step {identifier} ({node_id}): its owner decides"


def escalation_body(initiative: str, identifier: str, node_id: str, cause: str) -> str:
    return (
        f"Step {identifier} ({node_id}) of {initiative} is stuck: {cause}. Mandate woke its "
        "assignee once and it is still stuck. Mandate does not accept work or close a step on a "
        "timeout, so you decide the way out, on this issue, with your reason: wake the step "
        "again with a comment saying what is missing, ask the operator to stop the initiative, "
        "or say what must change. Then finish this issue with your decision as its comment."
    )
