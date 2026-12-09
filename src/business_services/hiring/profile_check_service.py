"""Checks every agent's effective tool profile (never the access preview) against the manifest
after each catalog refresh and install (HIR-05, ADR-009). A tool an agent should not have comes
from a profile Mandate does not own bound to that agent, or from Mandate's own profile drifting:
Mandate unbinds the foreign profile from the agent, records the removal, and reads again. A tool
still extra, a tool missing, or a trust rule on a ceiling tool (CEL-02) leaves the programme not
ready with its cause."""

import hashlib

from injector import inject
from pydantic import JsonValue

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.hiring.hire_stamp import hire_stamp
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.mcp_settings import McpSettings
from src.configs.programme_settings import ProgrammeSettings
from src.engine.hiring.profile_rules import ceiling_trust_rules, profile_drift
from src.engine.hiring.tool_access_rules import ACTIVE, profile_key, wanted_entry_ids
from src.engine.ledger.idempotency_key import idempotency_key
from src.infra_services.paperclip_service import PaperclipService
from src.models.hiring_models import ConnectionKeyType, LoadedManifest, ProfileCheckReport
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType
from src.models.paperclip_models import CatalogEntry
from src.models.tool_models import MANDATE_TOOLS, GatewayPolicyType

_AGENT = "agent"


class ProfileCheckService(BaseBusinessService):
    @inject
    def __init__(self, paperclip: PaperclipService, ledger: LedgerService) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._ledger = ledger
        self._label = McpSettings.get_instance().connection_label
        self._programme = ProgrammeSettings.get_instance().name

    async def check(
        self,
        loaded: LoadedManifest,
        agent_ids: dict[str, str],
        connections: dict[ConnectionKeyType, str],
    ) -> ProfileCheckReport:
        catalogs = {
            key: await self._paperclip.connection_catalog(connection_id)
            for key, connection_id in connections.items()
        }
        removed: list[str] = []
        causes: list[str] = []
        for persona, spec in sorted(loaded.manifest.personas.items()):
            agent_id = agent_ids[persona]
            wanted = {
                connections[key]: _names(
                    wanted_entry_ids(spec.tools, key, catalogs[key]), catalogs[key]
                )
                for key in connections
            }
            own = {profile_key(self._label, key, persona) for key in connections}
            effective = await self._paperclip.effective_tools(agent_id)
            drift = profile_drift(wanted, effective.allowed_tools)
            if drift.extra:
                for profile in effective.profiles:
                    bound_here = any(
                        b.target_type == _AGENT and b.target_id == agent_id
                        for b in profile.bindings
                    )
                    if profile.profile_key not in own and bound_here:
                        await self._paperclip.unbind_profile(profile.id, _AGENT, agent_id)
                        removed.append(f"{persona}: unbound {profile.profile_key}")
                effective = await self._paperclip.effective_tools(agent_id)
                drift = profile_drift(wanted, effective.allowed_tools)
            for connection_id, tool in drift.extra:
                causes.append(f"{persona} holds {tool} on {connection_id}, not in its role")
            for connection_id, tool in drift.missing:
                causes.append(f"{persona} lacks {tool} on {connection_id}")
        ceiling_ids = [
            entry.id
            for entry in catalogs.get(ConnectionKeyType.MANDATE, [])
            if entry.status == ACTIVE
            and any(
                t.name == entry.tool_name and t.gateway_policy is GatewayPolicyType.REQUIRE_APPROVAL
                for t in MANDATE_TOOLS
            )
        ]
        for rule in ceiling_trust_rules(await self._paperclip.trust_rules(), ceiling_ids):
            causes.append(f"trust rule {rule.id} lets a ceiling tool run without approval")
        report = ProfileCheckReport(removed=tuple(removed), causes=tuple(causes))
        if removed:
            await self._record(loaded, report)
        return report

    async def _record(self, loaded: LoadedManifest, report: ProfileCheckReport) -> None:
        digest = hashlib.sha256("\n".join(report.removed).encode()).hexdigest()[:12]
        await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(
                    self._programme,
                    None,
                    None,
                    1,
                    f"profile-drift-{loaded.manifest_hash[:16]}-{digest}",
                ),
                entry_type=LedgerEntryType.PROFILE_DRIFT_REMOVED,
                programme=self._programme,
                actor="mandate",
                version_stamp=hire_stamp(loaded.manifest_hash),
                payload={"removed": list[JsonValue](report.removed)},
            )
        )


def _names(entry_ids: frozenset[str], catalog: list[CatalogEntry]) -> frozenset[str]:
    return frozenset(e.tool_name for e in catalog if e.id in entry_ids)
