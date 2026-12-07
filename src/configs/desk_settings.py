"""Desk settings: where the programme's shared repo checkouts (the desks) live, and whose they are.

A desk is one checkout of a programme repo on a volume Mandate and Paperclip both mount at the same
path, so the agents work in the folder the forge prepares (W2-T1, W2-T2).
"""

from pathlib import Path
from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings


class DeskSettings(BaseSettings):
    PREFIX: ClassVar[str] = "DESK"

    root: Path | None = Field(
        default=None, description="Where the desks live (the shared volume); None turns desks off"
    )
    owner_uid: int | None = Field(
        default=None, ge=0, description="The agents' user, who must own the desk after a prepare"
    )
    owner_gid: int | None = Field(default=None, ge=0)
    git_timeout_seconds: float = Field(default=300.0, gt=0)
    remote_base: str = Field(
        default="https://github.com",
        description="Where the programme repos are cloned from: <remote_base>/<owner>/<repo>.git",
    )
    meta_profile: str | None = Field(
        default=None,
        description=(
            "The pin's profile whose desk is the meta repo's (the pm lane); any other profile "
            "a workflow node names is a service repo's. Unset refuses every node desk."
        ),
    )
