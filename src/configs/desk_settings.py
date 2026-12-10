"""Desk settings (prefix DESK): where the desks live and the limits on git and check.py runs."""

from pathlib import Path
from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings


class DeskSettings(BaseSettings):
    PREFIX: ClassVar[str] = "DESK"

    root: Path = Field(description="Where desks live: <root>/<programme>/<initiative>/<repo>")
    agent_root: Path | None = Field(
        default=None,
        description="Where the agents see the desks (Paperclip mounts the same volume); the "
        "root itself when unset",
    )
    remote_base: str = Field(default="https://github.com")
    git_timeout_seconds: float = Field(default=300.0, gt=0)
    check_timeout_seconds: float = Field(default=120.0, gt=0)
    max_output_bytes: int = Field(default=1_000_000, gt=0)

    def agent_path(self, desk: Path) -> str:
        """A desk's path as the agents see it."""
        if self.agent_root is None:
            return str(desk)
        return str(self.agent_root / desk.relative_to(self.root))
