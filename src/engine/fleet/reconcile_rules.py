"""Pure rules for putting a fleet back to its configuration: what drifted on an agent, which
company-shared Claude account the Claude agents use, and what a binding must look like. No IO.

Drift is named by field, with what the agent held and what the catalogue says; a credential is never
read, only the ids of a shared account. Agents are updated in place and never deleted.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, JsonValue

from src.engine.fleet.rights_rules import rights_problems
from src.models.fleet_models import AgentRights, DriftItem

CLAUDE_PROVIDER = "anthropic"
CLAUDE_RUNTIME = "claude_local"
"""The catalogue's runtime for the agents that run a model on the company's Claude subscription."""
RUNNER_TYPE = "paperclip_runner"
"""What Paperclip turns a claude_local agent into: a runner whose config says which harness."""
AI_CONNECTION_KEY = "aiConnection"
ACTIVE_STATUS = "connected"


class SharedAccountProblemType(StrEnum):
    NONE = "create-company-shared-claude-account"
    AMBIGUOUS = "ambiguous-shared-account"


class AiAccount(BaseModel):
    """One account of the company's AI connections list: ids and labels only, never a credential."""

    model_config = ConfigDict(frozen=True, extra="ignore", populate_by_name=True)

    id: str
    grant_id: str
    provider: str
    method: str
    ownership: str
    status: str


class SharedAccount(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    connection_id: str
    grant_id: str
    provider: str
    method: str

    def binding(self) -> dict[str, JsonValue]:
        """The binding Paperclip reads: mode shared, with the connection and the grant."""
        return {
            "mode": "shared",
            "provider": self.provider,
            "method": self.method,
            "connectionId": self.connection_id,
            "grantId": self.grant_id,
        }


@dataclass(frozen=True)
class SharedAccountProblem:
    kind: SharedAccountProblemType
    detail: str


def choose_shared_account(accounts: Sequence[AiAccount]) -> SharedAccount | SharedAccountProblem:
    """The company's one active shared (organization) Claude account. None is a wait for a person
    to create it; more than one is refused, because Mandate will not pick between two."""
    found = [
        a
        for a in accounts
        if a.provider == CLAUDE_PROVIDER and a.ownership == "shared" and a.status == ACTIVE_STATUS
    ]
    if not found:
        return SharedAccountProblem(
            SharedAccountProblemType.NONE, "the company has no active shared Claude account"
        )
    if len(found) > 1:
        return SharedAccountProblem(
            SharedAccountProblemType.AMBIGUOUS,
            f"the company has {len(found)} active shared Claude accounts",
        )
    only = found[0]
    return SharedAccount(
        connection_id=only.id, grant_id=only.grant_id, provider=only.provider, method=only.method
    )


class LiveAgent(BaseModel):
    """What Paperclip holds for one agent, as read back."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    adapter_type: str
    adapter_config: dict[str, JsonValue]
    runtime_config: dict[str, JsonValue]
    desired_skills: frozenset[str]
    persona_hash: str | None
    rights: AgentRights
    rights_reported: bool = True
    """False when Paperclip has not reported canAssignTasks (a new agent): its rights are not set."""


class WantedAgent(BaseModel):
    """What the catalogue says one agent is."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    runtime: str
    model: str | None
    adapter_config: dict[str, str]
    skills: frozenset[str]
    persona_hash: str | None
    coordinator: bool
    binding: dict[str, JsonValue] | None
    """The shared account binding a Claude agent must hold; None for an agent with no model."""
    manage_binding: bool = True
    """False leaves the agent's own connection alone (no shared account is required here)."""


def adapter_matches(live_type: str, live_config: dict[str, JsonValue], runtime: str) -> bool:
    """Paperclip turns a `<harness>_local` agent into a paperclip_runner whose config names the
    harness (claude_local is a runner for claude, codex_local one for codex): the two are the same
    runtime. Anything else must be exactly the catalogue's."""
    if live_type == runtime:
        return True
    return (
        runtime.endswith("_local")
        and live_type == RUNNER_TYPE
        and live_config.get("acpxAgent") == runtime.removesuffix("_local")
    )


def agent_drift(live: LiveAgent, wanted: WantedAgent) -> tuple[DriftItem, ...]:
    """Every way the agent differs from the catalogue; empty when nothing drifted."""
    drift: list[DriftItem] = []
    if live.name != wanted.name:
        drift.append(DriftItem(field="name", found=live.name, wanted=wanted.name))
    if not adapter_matches(live.adapter_type, live.adapter_config, wanted.runtime):
        drift.append(DriftItem(field="runtime", found=live.adapter_type, wanted=wanted.runtime))
    if wanted.model is not None and live.adapter_config.get("model") != wanted.model:
        drift.append(
            DriftItem(
                field="model", found=str(live.adapter_config.get("model")), wanted=wanted.model
            )
        )
    for key, value in sorted(wanted.adapter_config.items()):
        if live.adapter_config.get(key) != value:
            drift.append(
                DriftItem(
                    field=f"adapter-config.{key}",
                    found=str(live.adapter_config.get(key)),
                    wanted=value,
                )
            )
    drift.extend(_binding_drift(live.runtime_config, wanted))
    if live.desired_skills != wanted.skills:
        drift.append(
            DriftItem(
                field="skills",
                found=_slugs(live.desired_skills),
                wanted=_slugs(wanted.skills),
            )
        )
    if wanted.persona_hash is not None and live.persona_hash != wanted.persona_hash:
        drift.append(
            DriftItem(field="persona", found=str(live.persona_hash), wanted=wanted.persona_hash)
        )
    problems = rights_problems(live.rights, wanted.coordinator)
    if not live.rights_reported:
        problems = ("canAssignTasks is not set", *problems)
    if problems:
        drift.append(DriftItem(field="rights", found="; ".join(problems), wanted="least rights"))
    return tuple(drift)


def _slugs(keys: Collection[str]) -> str:
    """Skill keys as their short names, for a ledger entry and a message people read."""
    return ",".join(sorted(key.rsplit("/", 1)[-1] for key in keys)) or "none"


def _binding_drift(runtime_config: dict[str, JsonValue], wanted: WantedAgent) -> list[DriftItem]:
    held = runtime_config.get(AI_CONNECTION_KEY)
    if not wanted.manage_binding:
        return []
    if wanted.binding is None:
        if held is None:
            return []
        return [DriftItem(field="ai-connection", found=_mode(held), wanted="none")]
    if held == wanted.binding:
        return []
    return [DriftItem(field="ai-connection", found=_mode(held), wanted="shared")]


def _mode(binding: JsonValue) -> str:
    """How a binding is described in a ledger entry: its mode, never its ids or anything secret."""
    if isinstance(binding, dict):
        mode = binding.get("mode")
        return str(mode) if mode is not None else "unknown"
    return "none" if binding is None else "unknown"


def repaired_runtime_config(
    live: dict[str, JsonValue], wanted: WantedAgent
) -> dict[str, JsonValue]:
    """The runtime config to write: a coordinator's is empty (Paperclip drops an AI connection only
    when the whole config is `{}`; a patch of `aiConnection: null` is refused), a Claude agent's
    keeps what it had and holds the shared binding."""
    if wanted.binding is None:
        return {} if wanted.manage_binding else live
    return {**live, AI_CONNECTION_KEY: wanted.binding}


def changed_fields(drift: Collection[DriftItem]) -> frozenset[str]:
    return frozenset(item.field.split(".")[0] for item in drift)
