"""Runner settings: where Temporal is, the task queue, who decides hires, and what is polled."""

from typing import ClassVar

from pydantic import Field, field_validator

from src.configs.base_settings import BaseSettings
from src.models.assignment_watch_models import MIN_STALL_SECONDS
from src.models.skeleton_models import TrustedSkeleton


class RunnerSettings(BaseSettings):
    """Settings of the worker that runs work items and polls the gates."""

    PREFIX: ClassVar[str] = "RUNNER"

    temporal_address: str = Field(default="localhost:7233", min_length=1)
    task_queue: str = Field(default="mandate-runner", min_length=1)
    hiring_holders: tuple[str, ...] = Field(
        default=(), description="Paperclip user ids whose hiring decisions count"
    )
    outline_leads: tuple[str, ...] = Field(
        default=(),
        description=(
            "Who may submit outlines: the programme leads, as Paperclip user ids. A person has "
            "the same id here and in RUNNER_OUTLINE_HOLDERS, or the lead could accept their own outline"
        ),
    )
    outline_holders: tuple[str, ...] = Field(
        default=(),
        description=(
            "Paperclip user ids whose outline and programme decisions count. A person has the "
            "same id here and in RUNNER_OUTLINE_LEADS"
        ),
    )
    product_managers: tuple[str, ...] = Field(
        default=(), description="Paperclip user ids of the people who hold the PM role"
    )
    poll_issue_ids: tuple[str, ...] = Field(
        default=(), description="Work item issues whose gates and branches are polled"
    )
    poll_interval_seconds: int = Field(default=300, ge=10)
    stall_after_seconds: int = Field(
        default=1800,
        ge=MIN_STALL_SECONDS,
        description="How long an assigned step may go without a run before it is escalated",
    )
    assignment_watch_interval_seconds: int = Field(default=300, ge=10)
    walking_skeletons: tuple[TrustedSkeleton, ...] = Field(
        default=(),
        description=(
            "The programmes' walking skeletons, from deployed configuration only: for each "
            "programme slug, the work item and the PRD pull request that are its skeleton. A "
            "work item that is not named here is never exempt from readiness"
        ),
    )

    @field_validator("walking_skeletons")
    @classmethod
    def _one_skeleton_per_programme(
        cls, named: tuple[TrustedSkeleton, ...]
    ) -> tuple[TrustedSkeleton, ...]:
        slugs = [entry.programme for entry in named]
        if len(set(slugs)) != len(slugs):
            raise ValueError("a programme has at most one walking skeleton")
        return named
