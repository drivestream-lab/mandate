"""Runner settings: where Temporal is, the task queue, who decides hires, and the assignment watch."""

from typing import ClassVar

from pydantic import AliasChoices, Field

from src.configs.base_settings import BaseSettings
from src.models.assignment_watch_models import MIN_STALL_SECONDS


class RunnerSettings(BaseSettings):
    """Settings of the worker that runs the scheduled assignment watch."""

    PREFIX: ClassVar[str] = "RUNNER"

    temporal_address: str = Field(default="localhost:7233", min_length=1)
    temporal_namespace: str = Field(
        default="default",
        min_length=1,
        validation_alias=AliasChoices("TEMPORAL_NAMESPACE", "RUNNER_TEMPORAL_NAMESPACE"),
        description="The Temporal namespace the API starts items in and the worker serves",
    )
    task_queue: str = Field(default="mandate-runner", min_length=1)
    hiring_holders: tuple[str, ...] = Field(
        default=(), description="Paperclip user ids whose hiring decisions count"
    )
    stall_after_seconds: int = Field(
        default=1800,
        ge=MIN_STALL_SECONDS,
        description="How long an assigned step may go without a run before it is escalated",
    )
    assignment_watch_interval_seconds: int = Field(default=300, ge=10)
