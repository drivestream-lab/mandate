"""What each persona's agent must hold, and where a live agent differs (HIR-01). Pure."""

from collections.abc import Iterable, Iterator

from src.models.hiring_models import HiringManifest, WantedAgent
from src.models.paperclip_models import Agent, CompanySkill

METADATA_KEY = "mandate"
GITHUB_SKILL_SOURCE = "github"


class SkillsMissingError(LookupError):
    """A skill the manifest names is not in the company at the pinned commit."""


def agent_name(programme: str, persona: str) -> str:
    return f"{programme} {persona}"


def hire_order(manifest: HiringManifest) -> list[str]:
    """Personas superiors first, so each agent's superior exists before it."""
    ordered: list[str] = []
    remaining = dict(manifest.personas)
    while remaining:
        ready = sorted(
            name
            for name, spec in remaining.items()
            if spec.reports_to is None or spec.reports_to in ordered
        )
        ordered.extend(ready)
        for name in ready:
            del remaining[name]
    return ordered


def pinned_skill_keys(
    listing: Iterable[CompanySkill], skills: Iterable[str], commit: str
) -> dict[str, str]:
    """Each skill's company key at the pinned commit; one missing or ambiguous is refused."""
    keys: dict[str, str] = {}
    missing: list[str] = []
    for skill in sorted(set(skills)):
        found = sorted(
            s.key
            for s in listing
            if s.slug == skill and s.source_type == GITHUB_SKILL_SOURCE and s.source_ref == commit
        )
        if not found:
            missing.append(skill)
        else:
            keys[skill] = found[0]
    if missing:
        raise SkillsMissingError(f"not in the company at {commit[:7]}: {', '.join(missing)}")
    return keys


def wanted_agent(
    manifest: HiringManifest,
    programme: str,
    persona: str,
    reports_to: str | None,
    skill_keys: dict[str, str],
) -> WantedAgent:
    spec = manifest.personas[persona]
    runtime = manifest.runtime
    return WantedAgent(
        persona=persona,
        name=agent_name(programme, persona),
        title=spec.title,
        paperclip_role=spec.paperclip_role,
        reports_to=reports_to,
        adapter_type=runtime.adapter_type,
        adapter_config={
            "model": spec.model,
            "provider": runtime.provider,
            "acpxAgent": runtime.acpx_agent,
            "acpxPermissionMode": runtime.acpx_permission_mode,
        },
        budget_monthly_cents=spec.budget_monthly_cents,
        metadata={
            "programme": programme,
            "persona": persona,
            "role": spec.contract_role or persona,
            "stance": spec.stance.value,
        },
        skill_keys=tuple(sorted(skill_keys[skill] for skill in spec.skills)),
        can_assign_tasks=spec.asks,
    )


def agent_changes(agent: Agent, wanted: WantedAgent) -> Iterator[str]:
    """The fields of a live agent that differ from what the manifest wants (not skills or rights,
    which have their own calls)."""
    if agent.title != wanted.title:
        yield "title"
    if agent.role != wanted.paperclip_role:
        yield "role"
    if agent.reports_to != wanted.reports_to:
        yield "reports-to"
    if agent.adapter_type != wanted.adapter_type:
        yield "adapter-type"
    if any(agent.adapter_config.get(k) != v for k, v in wanted.adapter_config.items()):
        yield "adapter-config"
    if agent.budget_monthly_cents != wanted.budget_monthly_cents:
        yield "budget"
    held = (agent.metadata or {}).get(METADATA_KEY)
    if not isinstance(held, dict) or any(held.get(k) != v for k, v in wanted.metadata.items()):
        yield "metadata"


def find_agent(agents: Iterable[Agent], name: str) -> Agent | None:
    """The live agent with this name; a terminated agent is not one."""
    found = [a for a in agents if a.name == name and a.status != "terminated"]
    if len(found) > 1:
        raise LookupError(f"{len(found)} agents are named {name}")
    return found[0] if found else None
