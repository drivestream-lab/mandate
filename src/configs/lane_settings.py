"""Lane settings: policy v0's window and the waits around an agent's work."""

from pathlib import Path
from typing import ClassVar

from pydantic import Field, model_validator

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
    block_timeout_seconds: int = Field(
        default=10_800,
        ge=1,
        description="The block activity's start-to-close timeout, and so the longest one block can "
        "hold a desk",
    )
    desk_margin_seconds: int = Field(
        default=300,
        ge=0,
        description="Margin on top of the block timeout: how long an item waits for a busy desk, "
        "and how much of the block timeout a step's own timeout must leave free",
    )
    block_attempts: int = Field(
        default=3,
        ge=1,
        description="Attempts the block activity has: a holding block may be retried, so a desk "
        "can be held for this many block timeouts",
    )
    desk_retry_seconds: float = Field(
        default=2.0, gt=0, description="First pause between desk retries; it doubles up to the cap"
    )
    desk_retry_max_seconds: float = Field(
        default=60.0, gt=0, description="The longest pause between desk retries"
    )
    poll_seconds: float = Field(default=2.0, gt=0, description="How often Paperclip is read")
    meta_repo: str = Field(default="mandate-sandbox-meta", min_length=1)
    base_branch: str = Field(default="develop", min_length=1)
    catalogue_file: Path = Field(
        default=Path(__file__).resolve().parents[2] / "fleet" / "catalogue.yaml"
    )
    personas_dir: Path = Field(default=Path(__file__).resolve().parents[2] / "personas")
    policy_version: str = Field(default="0.1.0", min_length=1)
    forge_policy_file: Path = Field(
        default=Path(__file__).resolve().parents[2] / "policy" / "forge.yaml"
    )
    authority_policy_file: Path = Field(
        default=Path(__file__).resolve().parents[2] / "policy" / "delivery-authority.yaml"
    )
    stamp_profile: str = Field(default="mandate", min_length=1)
    stamp_models: tuple[str, ...] = Field(default=("claude-haiku-5-5",), min_length=1)

    @model_validator(mode="after")
    def _a_step_fits_inside_its_block(self) -> "LaneSettings":
        """ER-09: a step that may run longer than its block's timeout would be cut off by Temporal
        (and fail with its timeout, not a named reason), so the process does not start."""
        if self.step_timeout_seconds + self.desk_margin_seconds > self.block_timeout_seconds:
            raise ValueError(
                f"LANE_STEP_TIMEOUT_SECONDS ({self.step_timeout_seconds}) plus "
                f"LANE_DESK_MARGIN_SECONDS ({self.desk_margin_seconds}) does not fit inside "
                f"LANE_BLOCK_TIMEOUT_SECONDS ({self.block_timeout_seconds}): raise the block "
                "timeout or lower the step timeout"
            )
        return self
