"""The initiative workflow's pure rules and the worker's registries (ADR-003)."""

from pathlib import Path

import pytest

from src.activities.activity_registry import activity_handlers
from src.di.dependency_container import configure_container
from src.engine.workflow_rules import TriggerRefusedError, initiative_workflow_id, state_after
from src.models.workflow_models import ActivityNameType, OperatorTriggerType, WorkflowStateType
from tests._helpers.process_environment import fresh_container, write_full_settings


def test_the_workflow_id_is_derived_from_programme_and_initiative() -> None:
    assert (
        initiative_workflow_id("mandate-sandbox", "INIT-1") == "initiative-mandate-sandbox-INIT-1"
    )


def test_triggers_move_the_state_and_a_stopped_workflow_takes_none() -> None:
    running, paused, stopped = (
        WorkflowStateType.RUNNING,
        WorkflowStateType.PAUSED,
        WorkflowStateType.STOPPED,
    )
    assert state_after(running, OperatorTriggerType.PAUSE) is paused
    assert state_after(paused, OperatorTriggerType.RESUME) is running
    assert state_after(paused, OperatorTriggerType.STOP) is stopped
    assert state_after(running, OperatorTriggerType.START) is running
    for trigger in OperatorTriggerType:
        with pytest.raises(TriggerRefusedError):
            state_after(stopped, trigger)
    with pytest.raises(TriggerRefusedError):
        state_after(running, OperatorTriggerType.RESUME)


def test_every_activity_name_a_workflow_calls_is_registered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_full_settings(tmp_path, monkeypatch)
    with fresh_container():
        handlers = activity_handlers(configure_container())
    assert set(handlers) == set(ActivityNameType)
