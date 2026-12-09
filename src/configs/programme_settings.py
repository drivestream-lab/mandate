"""The programme this deployment serves (prefix PROGRAMME): its name, meta repo, base branch and
the pin it runs on. One programme per deployment in G2 (multi-programme is G11)."""

from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings


class ProgrammeSettings(BaseSettings):
    PREFIX: ClassVar[str] = "PROGRAMME"

    name: str = Field(min_length=1, description="The programme, for example mandate-sandbox")
    meta_repo: str = Field(min_length=1, description="The repo the pm lane works in")
    base_branch: str = Field(default="develop")
    pin: str = Field(default="v3.0.0-rc.7", description="The prayog-skills tag it runs on")
