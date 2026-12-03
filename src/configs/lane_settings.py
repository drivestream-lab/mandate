"""Lane settings: policy v0's window and the waits around an agent's work."""

from pathlib import Path
from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings


class LaneSettings(BaseSettings):
    """How long Mandate waits for a person, for the decider's answer and for a step."""

    PREFIX: ClassVar[str] = "LANE"

    human_window_seconds: int = Field(
        default=600, ge=1, description="Policy window: how long a person has to step in (10m)"
    )
    answer_timeout_seconds: int = Field(
        default=900, ge=1, description="How long the decider has to answer one ask"
    )
    step_timeout_seconds: int = Field(
        default=3600, ge=1, description="How long an agent has to finish a step: the stall window"
    )
    poll_seconds: float = Field(default=2.0, gt=0, description="How often Paperclip is read")
    decider_role: str = Field(default="intent-decider", min_length=1)
    meta_repo: str = Field(default="mandate-sandbox-meta", min_length=1)
    base_branch: str = Field(default="develop", min_length=1)
    branch_prefix: str = Field(
        default="lane", min_length=1, description="Item branches are named <prefix>/<initiative>"
    )
    catalogue_file: Path = Field(
        default=Path(__file__).resolve().parents[2] / "fleet" / "catalogue.yaml"
    )
    policy_version: str = Field(default="0.1.0", min_length=1)
    stamp_skill: str = Field(default="sign-gate", min_length=1)
    stamp_skill_version: str = Field(default="3.0.0-rc.5", min_length=1)
    stamp_profile: str = Field(default="mandate", min_length=1)
    stamp_kind: str = Field(default="initiative", min_length=1)
    stamp_models: tuple[str, ...] = Field(default=("claude-haiku-5-5",), min_length=1)
