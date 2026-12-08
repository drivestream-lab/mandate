"""Where the gate's clean checkouts of a head live while a script runs on them."""

import tempfile
from pathlib import Path
from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings


class GateCheckoutSettings(BaseSettings):
    PREFIX: ClassVar[str] = "GATE_CHECKOUT"

    root: Path = Field(
        default_factory=lambda: Path(tempfile.gettempdir()) / "mandate-gate-checkouts",
        description="A folder for the short-lived checkouts; each is removed after use",
    )
    git_timeout_seconds: float = Field(default=300.0, gt=0)
    remote_base: str = Field(
        default="https://github.com",
        description="Where the repos are cloned from: <remote_base>/<owner>/<repo>.git",
    )
