"""Fleet models: the catalogue Mandate keeps, the lane it is checked against, the plan of agents
that comes out, and the state of enrolling that plan in a programme's Paperclip company.

The catalogue says how each contract role is set up (runtime, model, persona, skills, card). The
lane and the roles come from the pinned delivery contract and workflow, never from here. Every
refusal has a name of Mandate's own; the contract's names are used unchanged.
"""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.models.ledger_models import RungType
from src.models.persona_models import PersonaStanceType
from src.models.role_models import RoleCard

_NON_BLANK = r"\S"
_HEX_SHA256 = r"^[0-9a-f]{64}$"
_SLUG = r"^[a-z][a-z0-9-]{0,19}$"
_COMMIT = r"^[0-9a-f]{40}$"


class FleetRefusalType(StrEnum):
    """Why an enrolment is refused. Each is a name in a ledger entry and in the state's reason."""

    PIN_MISMATCH = "pin-mismatch"
    UNKNOWN_ROLE = "unknown-role"
    NO_BASELINE_FOR_ROLE = "no-baseline-for-role"
    SKILL_NOT_OF_ROLE = "skill-not-of-role"
    ROLE_SKILL_UNASSIGNED = "role-skill-unassigned"
    SKILL_NOT_PINNED = "skill-not-pinned"
    PERSONA_DIGEST_MISMATCH = "persona-digest-mismatch"
    UNEXPECTED_PROVISIONER_GRANT = "unexpected-provisioner-grant"
    SECRETS_KEY_NOT_READY = "secrets-key-not-ready"
    SKILL_POLICY_OPEN = "skill-policy-open"
    SKILL_NOT_BYTE_EQUAL = "skill-not-byte-equal"
    AGENT_NOT_PAUSED = "agent-not-paused"
    AGENT_NOT_SWITCHED_ON = "agent-not-switched-on"
    LEAST_RIGHTS_NOT_HELD = "least-rights-not-held"
    CARD_NOT_OF_ROLE = "card-not-of-role"
    UNEXPECTED_AGENT = "unexpected-agent"
    ADAPTER_REPORT_UNREADABLE = "adapter-report-unreadable"
    INPUTS_UNREADABLE = "inputs-unreadable"
    AMBIGUOUS_SHARED_ACCOUNT = "ambiguous-shared-account"
    REPAIR_NOT_HELD = "repair-not-held"


class FleetRefusedError(Exception):
    """An enrolment is refused by name; the detail says what was found."""

    def __init__(self, refusal: FleetRefusalType, detail: str) -> None:
        super().__init__(f"{refusal.value}: {detail}")
        self.refusal = refusal
        self.detail = detail


class _Catalogue(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CatalogueStance(_Catalogue):
    """One agent of a role: the persona it is given and the skills it holds."""

    persona: str = Field(min_length=1, pattern=_NON_BLANK, description="Path under the repo root")
    skills_from_role: tuple[str, ...] = Field(
        description="Skills of the role on the lane that this stance holds; none for no skill"
    )


class CatalogueCard(_Catalogue):
    """What a role card needs besides what the contract and the lane give."""

    version: int = Field(ge=1)
    responsibilities: tuple[str, ...] = Field(min_length=1)
    tools: tuple[str, ...] = Field(min_length=1)
    environments: tuple[str, ...] = Field(min_length=1)
    gates_held: tuple[str, ...] = Field(
        default=(), description="Gate classes the role decides, as the contract names them"
    )
    budget_monthly_cents: int = Field(gt=0)
    rung: RungType


class CatalogueRole(_Catalogue):
    """How one contract role is set up in Paperclip."""

    paperclip_role: str = Field(min_length=1, pattern=_NON_BLANK)
    runtime: str = Field(min_length=1, pattern=_NON_BLANK)
    model: str = Field(min_length=1, pattern=_NON_BLANK)
    adapter_config: dict[str, str] = Field(
        default_factory=dict, description="Runtime settings besides the model"
    )
    stances: dict[PersonaStanceType, CatalogueStance] = Field(min_length=1)
    card: CatalogueCard


class UnpricedUsageType(StrEnum):
    """Paperclip's budget rule for usage it cannot price (`unpricedUsagePolicy`): with `block`
    such usage trips the agent's hard stop, whatever it cost."""

    BLOCK = "block"
    ALLOW = "allow"


class CatalogueCoordinator(_Catalogue):
    """Mandate's own agent. It is not a contract role and holds no skill."""

    paperclip_role: str = Field(min_length=1, pattern=_NON_BLANK)
    runtime: str = Field(min_length=1, pattern=_NON_BLANK)
    adapter_config: dict[str, str] = Field(description="Runtime settings; no model is called")
    budget_monthly_cents: int = Field(gt=0)
    unpriced_usage: UnpricedUsageType = Field(
        description="Stated, never defaulted: the relay calls no model, so none of its runs has a "
        "price, and under Paperclip's default `block` its first run stops it for good"
    )


class CatalogueCoordinatorAgent(_Catalogue):
    """The delivery coordinator: a model agent with a persona, at the root of the company. Every
    team reports to it. It holds no skill; it takes the delivery's operational calls."""

    persona: str = Field(min_length=1, pattern=_NON_BLANK)
    paperclip_role: str = Field(min_length=1, pattern=_NON_BLANK)
    runtime: str = Field(min_length=1, pattern=_NON_BLANK)
    model: str = Field(min_length=1, pattern=_NON_BLANK)
    adapter_config: dict[str, str] = Field(default_factory=dict)
    card: CatalogueCard


class Catalogue(_Catalogue):
    """fleet/catalogue.yaml."""

    version: str = Field(min_length=1, pattern=_NON_BLANK)
    shared_persona: str | None = Field(
        default=None, description="A file appended to every agent's persona (how the team works)"
    )
    roles: dict[str, CatalogueRole] = Field(min_length=1)
    delivery_coordinator: CatalogueCoordinator
    """Mandate's relay: the process agent whose key Mandate carries and records with."""
    coordinator: CatalogueCoordinatorAgent | None = None
    """The delivery coordinator agent, when the programme has one."""


class LaneEntry(BaseModel):
    """One thing a role does on the lane: a skill it runs, or a gate it decides."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: str = Field(pattern=_SLUG)
    skill: str | None = None
    gate: str | None = Field(default=None, description="The gate id, when the role decides one")
    gate_class: str | None = None


class Lane(BaseModel):
    """The lane of the pinned workflow a profile starts at, up to and including its first merge gate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: str
    entries: tuple[LaneEntry, ...] = Field(min_length=1)

    def roles(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(entry.role for entry in self.entries))

    def skills_of(self, role: str) -> frozenset[str]:
        return frozenset(
            entry.skill for entry in self.entries if entry.role == role and entry.skill is not None
        )

    def gate_classes_of(self, role: str) -> frozenset[str]:
        return frozenset(
            entry.gate_class
            for entry in self.entries
            if entry.role == role and entry.gate_class is not None
        )


class SkillSource(BaseModel):
    """One skill of the pinned skills release, as Mandate read it: its files, by path."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    slug: str = Field(min_length=1)
    files: dict[str, str] = Field(description="Path in the skill folder to the file's text")


class PlannedAgent(BaseModel):
    """One agent the fleet will have, as the catalogue, the lane and the personas give it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: str = Field(pattern=_SLUG)
    stance: PersonaStanceType
    name: str = Field(min_length=1)
    setup_id: UUID
    paperclip_role: str
    runtime: str
    model: str
    adapter_config: dict[str, str]
    persona_file: str
    persona_version: str
    persona_text: str
    persona_hash: str = Field(pattern=_HEX_SHA256)
    skills: tuple[str, ...]
    budget_monthly_cents: int = Field(gt=0)
    rung: RungType
    card_digest: str = Field(pattern=_HEX_SHA256)


class FleetPlan(BaseModel):
    """Every agent of the fleet and Mandate's own agent, derived from the pin and the catalogue."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    catalogue_version: str
    catalogue_digest: str = Field(pattern=_HEX_SHA256)
    agents: tuple[PlannedAgent, ...] = Field(min_length=1)
    cards: dict[str, RoleCard] = Field(description="The role card of each role, by role name")
    coordinator_name: str
    coordinator_setup_id: UUID


class OnboardingStateType(StrEnum):
    """Where an enrolment stands. Each change is a ledger entry."""

    REGISTERING = "registering"
    PROVISIONING = "provisioning"
    WAITING_FOR_HUMAN = "waiting_for_human"
    READY = "ready"
    FAILED = "failed"


class AgentRights(BaseModel):
    """What an agent may do, as Paperclip reports it: the flags and the grants that matter."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    can_create_agents: bool
    can_create_skills: bool
    can_assign_tasks: bool
    can_assign_tasks_to_agents: bool
    can_configure_other_agents: bool
    grants: frozenset[str]


class AdapterReportType(StrEnum):
    """The status of the company-level adapter test."""

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class RegisterProgrammeRequest(BaseModel):
    """POST /api/v1/programmes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    meta_repo: str = Field(min_length=1, pattern=_NON_BLANK)
    paperclip_company_id: str = Field(min_length=1, pattern=_NON_BLANK)


class OnboardingRecord(BaseModel):
    """One enrolment of a programme: what it was asked on, and where it stands."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    onboarding_id: UUID
    programme: str
    company_id: str
    meta_repo: str
    input_digest: str = Field(pattern=_HEX_SHA256)
    meta_commit: str = Field(pattern=_COMMIT)
    registered_by: str
    state: OnboardingStateType
    reason: str | None = Field(default=None, description="A refusal name or the cause of a stop")
    detail: str | None = None
    agent_ids: dict[str, str] = Field(default_factory=dict, description="agent key to Paperclip id")
    updated_at: datetime


class ProgrammeRecord(BaseModel):
    """A programme and the Paperclip company it is enrolled in."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    programme: str
    company_id: str
    meta_repo: str
    coordinator_agent_id: str | None = None
    coordinator_key_file: str | None = None


class RegisterProgrammeResponse(BaseModel):
    """What POST answers: the enrolment to follow."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    onboarding_id: UUID
    programme: str
    state: OnboardingStateType


class ProgrammeStateResponse(BaseModel):
    """What GET answers: the programme's latest enrolment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    programme: str
    company_id: str
    onboarding_id: UUID
    state: OnboardingStateType
    reason: str | None
    detail: str | None
    agent_ids: dict[str, str]
    updated_at: datetime


class FleetStateRecord(BaseModel):
    """The ledger entry of an enrolment changing state."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    programme: str
    onboarding_id: UUID
    state: OnboardingStateType
    reason: str | None = None
    detail: str | None = None


class EnrolledAgentRecord(BaseModel):
    """One agent of an enrolled fleet, with what was read back from Paperclip."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: str
    stance: str
    agent_id: str
    model: str
    persona_hash: str = Field(pattern=_HEX_SHA256)
    skills_digest: str = Field(pattern=_HEX_SHA256)
    card_digest: str = Field(pattern=_HEX_SHA256)
    hire_digest: str = Field(pattern=_HEX_SHA256)


class FleetEnrolledRecord(BaseModel):
    """The ledger entry that says the fleet is on: the pin, the catalogue, the agents and checks."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    programme: str
    company_id: str
    onboarding_id: UUID
    meta_commit: str = Field(pattern=_COMMIT)
    skills_commit: str = Field(pattern=_COMMIT)
    catalogue_version: str
    catalogue_digest: str = Field(pattern=_HEX_SHA256)
    coordinator_agent_id: str
    agents: tuple[EnrolledAgentRecord, ...]
    checks: tuple[str, ...]


class DriftItem(BaseModel):
    """One thing an agent had drifted from the catalogue, by name: what it held and what it should
    hold. Never a credential: the ids of a shared account are not secrets, the account is."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    field: str
    found: str
    wanted: str


class FleetRepairedRecord(BaseModel):
    """The ledger entry of an agent put back to its configuration: which agent and what drifted."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    programme: str
    onboarding_id: UUID
    agent_key: str
    agent_id: str
    drifted: tuple[DriftItem, ...] = Field(min_length=1)
