"""Desk settings (prefix DESK): where the desks live and the limits on git and check.py runs."""

from pathlib import Path
from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings


class DeskSettings(BaseSettings):
    PREFIX: ClassVar[str] = "DESK"

    root: Path = Field(description="Where desks live: <root>/<programme>/<initiative>/<repo>")
    remote_base: str = Field(default="https://github.com")
    git_timeout_seconds: float = Field(default=300.0, gt=0)
    check_timeout_seconds: float = Field(default=120.0, gt=0)
    max_output_bytes: int = Field(default=1_000_000, gt=0)
