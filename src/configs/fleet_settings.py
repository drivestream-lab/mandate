"""Fleet settings: where the catalogue and personas are, and where the provisioning secrets are.

The provisioner's key and each company's coordinator key are files, read by path and never held
in a setting, logged or put in the ledger. The provisioner key lives under
~/.mandate/secrets/<env>/paperclip-provisioner/.
"""

from pathlib import Path
from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings

_REPO_ROOT = Path(__file__).resolve().parents[2]

NAMED_OPERATOR_GRANTS = (
    "audit:view_agent_actions",
    "commentary:view",
    "environments:manage",
    "tasks:assign",
    "tools:admin",
    "tools:manage_connections",
    "tools:manage_profiles",
    "tools:manage_runtime",
    "tools:use",
    "tools:view_audit",
    "users:invite",
)
"""What Paperclip's operator role adds to the four grants the provisioner needs (KD accepted these
for W2). Any other grant on the provisioner is refused."""


class FleetSettings(BaseSettings):
    """Settings of the fleet provisioning."""

    PREFIX: ClassVar[str] = "FLEET"

    paperclip_base_url: str = Field(
        description="Paperclip's address, for example http://paperclip:3100"
    )
    provisioner_key_file: Path = Field(description="File holding the provisioner's board key")
    coordinator_keys_dir: Path = Field(
        description="Folder holding one coordinator key file per company, never logged"
    )
    catalogue_file: Path = Field(default=_REPO_ROOT / "fleet" / "catalogue.yaml")
    personas_dir: Path = Field(default=_REPO_ROOT / "personas")
    catalogue_commit: str = Field(
        pattern=r"^[0-9a-f]{40}$",
        description="The Mandate commit the catalogue is kept at; every hire is pinned to it",
    )
    provisioner_extra_grants: tuple[str, ...] = Field(default=NAMED_OPERATOR_GRANTS)
    stale_after_seconds: int = Field(
        default=900,
        ge=60,
        description="How long an enrolment may stay registering or provisioning before a run "
        "that died is taken over",
    )
    require_shared_claude_account: bool = Field(
        default=True,
        description="Bind every Claude agent to the company's one shared Claude account, and wait "
        "for a person to create it when the company has none. Off only where no account can exist "
        "(a test stack): the agents' own connections are then left alone.",
    )
    request_timeout_seconds: float = Field(default=60.0, gt=0)
    skills_repo_owner_url: str = Field(
        default="https://github.com/drivestream-lab",
        description="Where Paperclip imports the pinned skills release from",
    )
