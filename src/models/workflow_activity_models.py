"""Typed names and payloads for the activities Temporal workflows call."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from src.models.assignment_watch_models import AssignmentSweepReport
from src.models.lane_models import BlockPlan, LaneState, NewWorkItemRequest


class ActivityNameType(StrEnum):
    """Every business-service activity a workflow may call, by name.

    A name is added here together with its input and output models and its registration in
    worker_main.py; a unit test fails when one is missing from the registry.
    """

    SWEEP_STEP_ASSIGNMENTS = "step.sweep_step_assignments"
    LANE_INTAKE = "lane.intake"
    LANE_BEGIN_BLOCK = "lane.begin_block"
    LANE_RUN_BLOCK = "lane.run_block"
    LANE_HOLD_RELEASED = "lane.hold_released"
    LANE_RESUME = "lane.resume"
    LANE_FAIL = "lane.fail"


class ActivityInput(BaseModel):
    """Base of every activity input model."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class ActivityOutput(BaseModel):
    """Base of every activity output model."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class AssignmentWatchInput(ActivityInput):
    """Nothing to say: the sweep reads every issue Mandate's agent filed."""


class AssignmentWatchResult(ActivityOutput):
    """What one sweep of the assignments found."""

    report: AssignmentSweepReport


class LaneIntakeInput(ActivityInput):
    """Start an item: who asked for what, in which programme and meta repo."""

    work_item_id: str
    programme: str
    meta_repo: str
    request: NewWorkItemRequest


class LaneStateResult(ActivityOutput):
    """The walk's state after an activity. `desk_busy` is the reason when a block could not start
    because its desk was busy: nothing ran, the workflow waits and runs the block again."""

    state: LaneState
    desk_busy: str | None = None


class LaneStateInput(ActivityInput):
    """The walk's state going into an activity."""

    state: LaneState


class LaneBlockResult(ActivityOutput):
    plan: BlockPlan


class LaneRunInput(ActivityInput):
    plan: BlockPlan


class LaneReleasedResult(ActivityOutput):
    released: bool


class LaneFailInput(ActivityInput):
    """An item whose workflow gave up: which one, and why."""

    work_item_id: str
    reason: str


class LaneFailResult(ActivityOutput):
    """Nothing to say: the item is marked."""
