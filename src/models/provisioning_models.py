"""Provisioning models: what Mandate reads from Paperclip's board API when it sets up a fleet.

Camel case on the wire, unknown fields ignored. Requests are camel case with nothing unexpected.
"""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue
from pydantic.alias_generators import to_camel

from src.models.fleet_models import UnpricedUsageType


class _Wire(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, frozen=True, extra="ignore"
    )


class _Request(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, frozen=True, extra="forbid"
    )

    def to_json(self) -> str:
        return self.model_dump_json(by_alias=True, exclude_none=True)


class WhoAmI(_Wire):
    user_id: str


class GrantRecord(_Wire):
    permission_key: str


class MemberRecord(_Wire):
    principal_id: str
    grants: tuple[GrantRecord, ...] = ()


class MemberList(_Wire):
    members: tuple[MemberRecord, ...]


class SecretProviderHealth(_Wire):
    provider: str
    status: str


class SecretProviderReport(_Wire):
    providers: tuple[SecretProviderHealth, ...]


class AgentFlags(_Wire):
    """The flags Paperclip reports. A flag that is absent is never read as false: the first two
    are required, and `can_assign_tasks` (which a new agent lacks until it is set) is None until
    Paperclip reports it, which the rights check refuses."""

    can_create_agents: bool
    can_create_skills: bool
    can_assign_tasks: bool | None = None


class AgentAccess(_Wire):
    grants: tuple[GrantRecord, ...]


class AgentDetail(_Wire):
    """An agent as the board reads it, with what it may do."""

    id: str
    name: str
    status: str
    lifecycle_state: str
    lifecycle_holds: tuple[str, ...] = ()
    adapter_type: str
    permissions: AgentFlags
    access: AgentAccess
    budget_monthly_cents: int = 0
    adapter_config: dict[str, JsonValue] = Field(default_factory=dict)
    runtime_config: dict[str, JsonValue] = Field(default_factory=dict)
    reports_to: str | None = None


class InteractionFlags(_Wire):
    can_assign_tasks_to_agents: bool
    can_configure_other_agents: bool


class InteractionReport(_Wire):
    effective: InteractionFlags


class SkillFileInventory(_Wire):
    path: str


class CompanySkill(_Wire):
    id: str
    key: str
    slug: str
    source_ref: str | None = None
    source_locator: str | None = None
    file_inventory: tuple[SkillFileInventory, ...] = ()


class SkillFile(_Wire):
    content: str


class SkillImportResult(_Wire):
    imported: tuple[CompanySkill, ...] = ()


class AgentSkillEntry(_Wire):
    key: str
    desired: bool = False


class AgentSkillReport(_Wire):
    entries: tuple[AgentSkillEntry, ...] = ()


class RevisionRef(_Wire):
    id: str


class InstructionsFile(_Wire):
    content: str
    content_hash: str
    revision: RevisionRef | None = None

    @property
    def revision_id(self) -> str | None:
        """The revision a later write is based on."""
        return None if self.revision is None else self.revision.id


class AdapterTestCheck(_Wire):
    code: str


class AdapterTestReport(_Wire):
    status: str
    checks: tuple[AdapterTestCheck, ...] = ()


class AgentKeyRecord(_Wire):
    token: str = Field(repr=False)


class CreatedAgent(_Wire):
    id: str
    lifecycle_holds: tuple[str, ...] = ()


class InstructionsBundle(_Request):
    files: dict[str, str]
    entry_file: str


class CreateAgentRequest(_Request):
    setup_id: str | None = None
    setup_agent_id: str | None = None
    name: str
    role: str
    title: str
    adapter_type: str
    adapter_config: dict[str, str]
    budget_monthly_cents: int
    metadata: dict[str, dict[str, str]]
    desired_skills: tuple[str, ...] = ()
    instructions_bundle: InstructionsBundle | None = None


class UpdateAgentRequest(_Request):
    """PATCH an agent in place: only what is set is sent. An empty runtime config is meaningful
    (it drops an AI connection), so it is sent when it is `{}`; only None is left out."""

    name: str | None = None
    adapter_type: str | None = None
    adapter_config: dict[str, str] | None = None
    runtime_config: dict[str, JsonValue] | None = None
    reports_to: str | None = None
    no_superior: bool = Field(
        default=False,
        description="Send reportsTo as null: the agent reports to nobody (the org ceiling)",
    )

    def to_json(self) -> str:
        body = self.model_dump(
            by_alias=True, exclude_none=True, exclude={"no_superior"}, mode="json"
        )
        if self.no_superior:
            body["reportsTo"] = None
        return json.dumps(body)


class SkillSyncRequest(_Request):
    mode: str = "replace"
    desired_skills: tuple[str, ...]


class AgentFlagsRequest(_Request):
    can_create_agents: bool
    can_create_skills: bool
    can_assign_tasks: bool


class InteractionFlagsRequest(_Request):
    can_assign_tasks_to_agents: bool
    can_configure_other_agents: bool


class GrantChangeRequest(_Request):
    permission_key: str
    enabled: bool


class BudgetPolicyRequest(_Request):
    """One agent's monthly budget policy (POST /api/companies/{id}/budgets/policies, board only)."""

    scope_type: Literal["agent"] = "agent"
    scope_id: str
    amount: int = Field(gt=0)
    hard_stop_enabled: Literal[True] = True
    unpriced_usage_policy: UnpricedUsageType


class SkillPolicyRequest(_Request):
    schema_version: int = 1
    expected_revision: int
    default_effect: str
    rules: tuple[dict[str, JsonValue], ...] = ()


class InstructionsWrite(_Request):
    path: str
    content: str
    base_revision_id: str | None = None


class AdapterTestRequest(_Request):
    adapter_config: dict[str, str]


class KeyRequest(_Request):
    name: str


class SkillImportRequest(_Request):
    source: str


class AiAccountList(_Wire):
    """The company's AI connections list: ids and labels of each account, never a credential."""

    connections: tuple["AiAccountWire", ...] = ()


class AiAccountWire(_Wire):
    id: str
    grant_id: str
    provider: str
    method: str
    ownership: str
    status: str


class DeskWorkspace(_Wire):
    """A project workspace as Paperclip reports it: where its agents work."""

    id: str
    cwd: str | None = None
    repo_url: str | None = None
    repo_ref: str | None = None
    is_primary: bool = False


class DeskProject(_Wire):
    """A project with its workspaces; Mandate keeps one per programme repo (a desk)."""

    id: str
    name: str
    workspaces: tuple[DeskWorkspace, ...] = ()

    @property
    def primary(self) -> DeskWorkspace | None:
        return next((w for w in self.workspaces if w.is_primary), None)


class DeskWorkspaceRequest(_Request):
    name: str
    cwd: str
    repo_url: str
    repo_ref: str
    is_primary: bool = True


class CreateDeskProjectRequest(_Request):
    name: str
    description: str
    workspace: DeskWorkspaceRequest
