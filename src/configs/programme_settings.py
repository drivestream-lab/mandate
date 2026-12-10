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
    initiative_prefix: str = Field(
        default="INIT-MANDATE",
        pattern=r"^[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*$",
        description="An initiative's id is this prefix and its brief's digest (INT-01)",
    )
    step_recovery_seconds: int = Field(
        default=600,
        ge=60,
        description="How long an open step may sit stuck before Mandate wakes it, and again "
        "before it escalates (WCH-02)",
    )
    step_settle_seconds: int = Field(
        default=30,
        ge=0,
        le=120,
        description="How long Mandate lets the agent's run end after an accepted handoff before "
        "it closes the step",
    )
