"""Hires the programme's agents (HIR-01, ADR-009): in the programme's configured company, one
agent per persona in the manifest, superiors first, created if missing and put back to the
manifest in place if not; skills synced from the pin's commit; rights granted by skill; the
override layer applied. Each hire is recorded with the manifest hash.

The company is the programme's existing Paperclip company, named in the deployment's settings:
its AI connection is a person's subscription login, so Mandate does not create companies.
"""

import hashlib

from injector import inject
from pydantic import JsonValue

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.hiring.hire_stamp import hire_stamp
from src.business_services.hiring.persona_override_service import PersonaOverrideService
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.programme_settings import ProgrammeSettings
from src.engine.hiring.agent_rules import (
    METADATA_KEY,
    SkillsMissingError,
    agent_changes,
    find_agent,
    hire_order,
    pinned_skill_keys,
    wanted_agent,
)
from src.engine.ledger.idempotency_key import idempotency_key
from src.infra_services.paperclip_service import PaperclipError, PaperclipService
from src.models.hiring_models import HiredAgent, HireReport, LoadedManifest, WantedAgent
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType
from src.models.paperclip_models import Agent, AiConnection

_SHARED = "shared"
_CONNECTED = "connected"


class HireRefusedError(PaperclipError):
    """The hire cannot go on; the message names the cause."""


class HiringService(BaseBusinessService):
    @inject
    def __init__(
        self,
        paperclip: PaperclipService,
        overrides: PersonaOverrideService,
        ledger: LedgerService,
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._overrides = overrides
        self._ledger = ledger
        self._programme = ProgrammeSettings.get_instance().name

    async def hire_agents(self, loaded: LoadedManifest) -> HireReport:
        company = await self._paperclip.company()
        if company.status != "active":
            raise HireRefusedError(f"company {company.name} is {company.status}")
        hired: list[HiredAgent] = []
        ids: dict[str, str] = {}
        for persona in hire_order(loaded.manifest):
            superior = loaded.manifest.personas[persona].reports_to
            agent = await self.hire_persona(
                loaded, self._programme, persona, None if superior is None else ids[superior]
            )
            ids[persona] = agent.agent_id
            hired.append(agent)
        return HireReport(
            programme=self._programme,
            company_id=company.id,
            manifest_hash=loaded.manifest_hash,
            agents=tuple(hired),
        )

    async def hire_persona(
        self, loaded: LoadedManifest, programme: str, persona: str, superior_id: str | None
    ) -> HiredAgent:
        """One persona's agent in the programme, created or put back to the manifest."""
        wanted = wanted_agent(
            loaded.manifest, programme, persona, superior_id, await self._skill_keys(loaded)
        )
        return await self._hire_one(loaded, programme, wanted, await self._ai_account())

    async def _ai_account(self) -> AiConnection:
        shared = [
            c
            for c in await self._paperclip.ai_connections()
            if c.ownership == _SHARED and c.status == _CONNECTED
        ]
        if len(shared) != 1:
            raise HireRefusedError(
                f"the company needs exactly one connected shared AI account, found {len(shared)}: "
                "a person connects it in Paperclip"
            )
        return shared[0]

    async def _skill_keys(self, loaded: LoadedManifest) -> dict[str, str]:
        manifest = loaded.manifest
        wanted = [s for spec in manifest.personas.values() for s in spec.skills]
        try:
            return pinned_skill_keys(
                await self._paperclip.company_skills(), wanted, manifest.pin_commit
            )
        except SkillsMissingError:
            await self._paperclip.import_skills(
                f"https://github.com/{manifest.skills_repo}/tree/{manifest.pin_commit}"
            )
        try:
            return pinned_skill_keys(
                await self._paperclip.company_skills(), wanted, manifest.pin_commit
            )
        except SkillsMissingError as error:
            raise HireRefusedError(str(error)) from error

    async def _hire_one(
        self, loaded: LoadedManifest, programme: str, wanted: WantedAgent, account: AiConnection
    ) -> HiredAgent:
        found = find_agent(await self._paperclip.agents(), wanted.name)
        created = found is None
        if found is None:
            agent = await self._paperclip.create_agent(_create_body(wanted, account))
            changed: list[str] = []
        else:
            agent = await self._paperclip.agent(found.id)
            changed = list(agent_changes(agent, wanted))
            if changed:
                agent = await self._paperclip.update_agent(agent.id, _update_body(agent, wanted))
        changed.extend(await self._skills(agent.id, wanted))
        changed.extend(await self._rights(agent, wanted))
        override = await self._overrides.apply(loaded, wanted.persona, agent.id)
        if override.changed and not created:
            changed.append("instructions")
        again = list(agent_changes(await self._paperclip.agent(agent.id), wanted))
        if again:
            raise HireRefusedError(f"{wanted.persona}: still differs after the hire: {again}")
        result = HiredAgent(
            persona=wanted.persona,
            agent_id=agent.id,
            created=created,
            changed=tuple(changed),
            instructions_hash=override.hash_after,
        )
        await self._record(loaded, programme, result)
        return result

    async def _skills(self, agent_id: str, wanted: WantedAgent) -> list[str]:
        held = (await self._paperclip.agent_skills(agent_id)).desired_skills
        if sorted(held) == list(wanted.skill_keys):
            return []
        await self._paperclip.sync_agent_skills(agent_id, list(wanted.skill_keys))
        after = (await self._paperclip.agent_skills(agent_id)).desired_skills
        if sorted(after) != list(wanted.skill_keys):
            raise HireRefusedError(f"{wanted.persona}: skills not held after the sync: {after}")
        return ["skills"]

    async def _rights(self, agent: Agent, wanted: WantedAgent) -> list[str]:
        """Rights by skill: an asker may assign tasks; nobody creates agents or skills or
        configures another agent."""
        changed: list[str] = []
        flags = agent.permissions
        if (
            flags.can_assign_tasks is not wanted.can_assign_tasks
            or flags.can_create_agents is not False
            or flags.can_create_skills is not False
        ):
            await self._paperclip.set_agent_permissions(
                agent.id, wanted.can_assign_tasks, can_create_agents=False
            )
            changed.append("rights")
        effective = (await self._paperclip.interaction_permissions(agent.id)).effective
        if (
            effective.can_assign_tasks_to_agents is not wanted.can_assign_tasks
            or effective.can_configure_other_agents
        ):
            await self._paperclip.set_interaction_permissions(agent.id, wanted.can_assign_tasks)
            changed.append("interaction-rights")
        held = await self._paperclip.agent(agent.id)
        effective = (await self._paperclip.interaction_permissions(agent.id)).effective
        if (
            held.permissions.can_assign_tasks is not wanted.can_assign_tasks
            or effective.can_assign_tasks_to_agents is not wanted.can_assign_tasks
        ):
            raise HireRefusedError(f"{wanted.persona}: rights not held after the grant")
        return changed

    async def _record(self, loaded: LoadedManifest, programme: str, agent: HiredAgent) -> None:
        what = hashlib.sha256(
            f"{agent.agent_id}|{agent.created}|{','.join(agent.changed)}|{agent.instructions_hash}".encode()
        ).hexdigest()[:12]
        await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(
                    programme,
                    None,
                    agent.persona,
                    1,
                    f"agent-hired-{loaded.manifest_hash[:16]}-{what}",
                ),
                entry_type=LedgerEntryType.AGENT_HIRED,
                programme=programme,
                actor="mandate",
                version_stamp=hire_stamp(loaded.manifest_hash),
                payload={
                    "persona": agent.persona,
                    "agent_id": agent.agent_id,
                    "created": agent.created,
                    "changed": list[JsonValue](agent.changed),
                    "instructions_hash": agent.instructions_hash,
                    "manifest_hash": loaded.manifest_hash,
                },
            )
        )


def _create_body(wanted: WantedAgent, account: AiConnection) -> dict[str, JsonValue]:
    return {
        "name": wanted.name,
        "role": wanted.paperclip_role,
        "title": wanted.title,
        "reportsTo": wanted.reports_to,
        "adapterType": wanted.adapter_type,
        "adapterConfig": dict[str, JsonValue](wanted.adapter_config),
        "budgetMonthlyCents": wanted.budget_monthly_cents,
        "desiredSkills": list[JsonValue](wanted.skill_keys),
        "metadata": {METADATA_KEY: dict[str, JsonValue](wanted.metadata)},
        "runtimeConfig": {
            "heartbeat": {"enabled": False},
            "aiConnection": {
                "mode": _SHARED,
                "method": account.method,
                "provider": account.provider,
                "grantId": account.grant_id,
                "connectionId": account.id,
            },
        },
        "permissions": {"canCreateAgents": False, "canCreateSkills": False},
    }


def _update_body(agent: Agent, wanted: WantedAgent) -> dict[str, JsonValue]:
    metadata: dict[str, JsonValue] = dict(agent.metadata or {})
    metadata[METADATA_KEY] = dict[str, JsonValue](wanted.metadata)
    return {
        "title": wanted.title,
        "role": wanted.paperclip_role,
        "reportsTo": wanted.reports_to,
        "adapterType": wanted.adapter_type,
        "adapterConfig": dict[str, JsonValue](wanted.adapter_config),
        "budgetMonthlyCents": wanted.budget_monthly_cents,
        "metadata": metadata,
    }
