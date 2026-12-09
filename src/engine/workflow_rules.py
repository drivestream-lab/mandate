"""Pure rules the initiative workflow and its clients share (ADR-003)."""

from src.models.workflow_models import OperatorTriggerType, WorkflowStateType


class TriggerRefusedError(ValueError):
    """The trigger does not apply in the workflow's current state."""


def initiative_workflow_id(programme: str, initiative: str) -> str:
    """One workflow per initiative, its id derived from the programme and the initiative."""
    return f"initiative-{programme}-{initiative}"


def programme_workflow_id(programme: str) -> str:
    """One programme workflow per programme: it hires and holds the readiness."""
    return f"programme-{programme}"


def state_after(state: WorkflowStateType, trigger: OperatorTriggerType) -> WorkflowStateType:
    """The state an operator trigger moves the workflow to; a trigger that does not apply is
    refused. A stopped workflow takes no trigger."""
    allowed: dict[tuple[WorkflowStateType, OperatorTriggerType], WorkflowStateType] = {
        (WorkflowStateType.RUNNING, OperatorTriggerType.START): WorkflowStateType.RUNNING,
        (WorkflowStateType.RUNNING, OperatorTriggerType.PAUSE): WorkflowStateType.PAUSED,
        (WorkflowStateType.PAUSED, OperatorTriggerType.RESUME): WorkflowStateType.RUNNING,
        (WorkflowStateType.RUNNING, OperatorTriggerType.STOP): WorkflowStateType.STOPPED,
        (WorkflowStateType.PAUSED, OperatorTriggerType.STOP): WorkflowStateType.STOPPED,
    }
    if (state, trigger) not in allowed:
        raise TriggerRefusedError(f"{trigger} does not apply to a {state} initiative")
    return allowed[(state, trigger)]
