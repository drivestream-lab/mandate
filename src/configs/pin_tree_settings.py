"""Pin tree settings: which prayog-skills commit Mandate runs the pin's scripts from, and where the
checkout is kept. The commit is Mandate's own (ER-09: an item pinned to another commit stops). Nothing here has a
default: a service that is asked for the tree without all three refuses, never guesses."""

from pathlib import Path
from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings


class PinTreeSettings(BaseSettings):
    PREFIX: ClassVar[str] = "PIN_TREE"

    repo: str | None = Field(
        default=None, min_length=3, description="The skills repo, `<owner>/<name>`"
    )
    commit: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{40}$", description="The pinned commit, in full"
    )
    cache_dir: Path | None = Field(
        default=None, description="Where checkouts are kept, one folder per commit; no default"
    )
    remote_base: str = Field(
        default="https://github.com", description="Cloned from <remote_base>/<repo>.git"
    )
    token_file: Path | None = Field(
        default=None, description="A file holding a read token for a private skills repo, if any"
    )
    git_timeout_seconds: float = Field(default=300.0, gt=0)
