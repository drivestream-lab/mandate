"""The hiring manifest per pin (HIR-01, ADR-009): per persona its model, the pin's skills it syncs,
its rights, its tool profile on each connection and its override layer; and what a hire records.

The manifest is a YAML file per pin version (config/pins/<pin>/hiring.yaml). It is validated here
at load; a file it names that is missing, or a persona that does not hold together, is refused.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.models.tool_models import MANDATE_TOOLS

_MANDATE_TOOL_NAMES = frozenset(tool.name for tool in MANDATE_TOOLS)


class StanceType(StrEnum):
    """How a persona works on a lane (the persona library's stances)."""

    BUILDER = "builder"
    JUDGE = "judge"
    OWNER = "owner"
    DECIDER = "decider"
    COORDINATOR = "coordinator"


class ConnectionKeyType(StrEnum):
    """Mandate's two connections on the gateway (ADR-004)."""

    MANDATE = "mandate"
    GITHUB_READ = "github-read"


class RuntimeSpec(BaseModel):
    """How Paperclip runs every hire of this pin (the agent's adapter)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    adapter_type: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    acpx_agent: str = Field(min_length=1)
    acpx_permission_mode: str = Field(min_length=1)


class ToolAccessSpec(BaseModel):
    """A persona's tool profile per connection; anything not listed is denied (HIR-03)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mandate: tuple[str, ...] = Field(default=(), description="Mandate's tools, by name")
    github_reads: bool = Field(
        default=False, description="Every read tool of the GitHub front (D23)"
    )

    @model_validator(mode="after")
    def _known_tools(self) -> "ToolAccessSpec":
        unknown = sorted(set(self.mandate) - _MANDATE_TOOL_NAMES)
        if unknown:
            raise ValueError(f"not a Mandate tool: {', '.join(unknown)}")
        if len(set(self.mandate)) != len(self.mandate):
            raise ValueError("a Mandate tool is listed twice")
        return self


class PersonaSpec(BaseModel):
    """One persona of the manifest: the agent hired for it in each programme."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1)
    paperclip_role: str = Field(min_length=1, description="Paperclip's agent role")
    contract_role: str | None = Field(
        description="The role as the pin's contract names it; None for a role of Mandate's own"
    )
    stance: StanceType
    reports_to: str | None = Field(description="Another persona, or None at the top")
    model: str = Field(min_length=1, description="D7: checked at readiness by a test-open")
    budget_monthly_cents: int = Field(ge=0)
    skills: tuple[str, ...] = Field(default=(), description="The pin's skills it syncs")
    asks: bool = Field(description="Its skills ask questions or confirmations (rights by skill)")
    tools: ToolAccessSpec = Field(default_factory=ToolAccessSpec)
    persona_file: str = Field(min_length=1, description="Its job description, under the pin dir")
    overrides: tuple[str, ...] = Field(
        default=(), description="Its own override files, after the shared ones (D5)"
    )


class HiringManifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: int = Field(ge=1)
    pin: str = Field(min_length=1)
    pin_commit: str = Field(min_length=40, max_length=40)
    skills_repo: str = Field(min_length=1, description="owner/repo of the pinned skills")
    models: tuple[str, ...] = Field(min_length=1, description="The models a persona may name")
    runtime: RuntimeSpec
    team_practice: str = Field(min_length=1, description="Appended to every persona")
    shared_overrides: tuple[str, ...] = Field(
        default=(), description="Override files every persona carries (D5)"
    )
    personas: dict[str, PersonaSpec] = Field(min_length=1)

    @model_validator(mode="after")
    def _org_holds_together(self) -> "HiringManifest":
        causes: list[str] = []
        for name, persona in self.personas.items():
            if persona.reports_to is not None and persona.reports_to not in self.personas:
                causes.append(f"{name} reports to {persona.reports_to}, who is not hired")
            if persona.model not in self.models:
                causes.append(f"{name} names model {persona.model}, not one of {self.models}")
            if persona.asks != ("ask" in persona.tools.mandate):
                causes.append(f"{name} asks, so it holds the ask tool, and only then")
            if len(set(persona.skills)) != len(persona.skills):
                causes.append(f"{name} lists a skill twice")
        tops = [name for name, persona in self.personas.items() if persona.reports_to is None]
        if len(tops) != 1:
            causes.append(f"exactly one persona reports to nobody, found {tops}")
        causes.extend(_cycles(self.personas))
        if causes:
            raise ValueError("; ".join(causes))
        return self

    def files(self) -> tuple[str, ...]:
        """Every file the manifest names, relative to its pin directory, each once."""
        named = [self.team_practice, *self.shared_overrides]
        for persona in self.personas.values():
            named.extend([persona.persona_file, *persona.overrides])
        return tuple(dict.fromkeys(named))


def _cycles(personas: dict[str, PersonaSpec]) -> list[str]:
    causes: list[str] = []
    for name in personas:
        seen = [name]
        current = personas[name].reports_to
        while current is not None and current in personas:
            if current in seen:
                causes.append(f"{name} reports in a cycle: {' -> '.join([*seen, current])}")
                break
            seen.append(current)
            current = personas[current].reports_to
    return causes


class LoadedManifest(BaseModel):
    """The manifest with every file it names, and the hash recorded with every hire (HIR-01)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    manifest: HiringManifest
    texts: dict[str, str] = Field(description="Each named file's content, by its relative path")
    manifest_hash: str = Field(min_length=64, max_length=64)


class OverrideResult(BaseModel):
    """An override applied to one agent's entry file, with the hashes before and after (HIR-02)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    persona: str
    agent_id: str
    hash_before: str
    hash_after: str
    changed: bool


class WantedAgent(BaseModel):
    """What one persona's agent must hold in Paperclip, from the manifest (HIR-01)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    persona: str
    name: str
    title: str
    paperclip_role: str
    reports_to: str | None = Field(description="The superior's agent id")
    adapter_type: str
    adapter_config: dict[str, str]
    budget_monthly_cents: int
    metadata: dict[str, str]
    skill_keys: tuple[str, ...]
    can_assign_tasks: bool


class HiredAgent(BaseModel):
    """One persona's agent after the hire: created or found, and what was put back."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    persona: str
    agent_id: str
    created: bool
    changed: tuple[str, ...]
    instructions_hash: str


class HireReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    programme: str
    company_id: str
    manifest_hash: str
    agents: tuple[HiredAgent, ...]


class ToolAccessReport(BaseModel):
    """Mandate's connections after the hire, and what it had to set or put back (HIR-03)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    connections: dict[ConnectionKeyType, str] = Field(description="Connection id by key")
    changes: tuple[str, ...]


class ProfileDrift(BaseModel):
    """Where an agent's effective tools differ from its role's (HIR-05): (connection, tool) pairs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    extra: tuple[tuple[str, str], ...]
    missing: tuple[tuple[str, str], ...]


class ProfileCheckReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    removed: tuple[str, ...] = Field(description="What was taken away, per agent")
    causes: tuple[str, ...] = Field(description="Why the profiles are not as declared; empty if ok")


class CheckResult(BaseModel):
    """One readiness check: what was checked, whether it passed, and its cause or evidence."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    subject: str
    passed: bool
    detail: str


class ReadinessReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    models: tuple[CheckResult, ...]
    apps: tuple[CheckResult, ...]

    @property
    def causes(self) -> tuple[str, ...]:
        return tuple(f"{c.subject}: {c.detail}" for c in (*self.models, *self.apps) if not c.passed)
