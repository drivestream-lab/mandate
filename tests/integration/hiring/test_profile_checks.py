"""Effective-profile checks on 3190 (HIR-05): a profile Mandate does not own, bound to an agent
whose role has no Mandate tool, is found in the agent's effective profile, unbound, and recorded;
afterwards every agent's effective tools are exactly its role's."""

import uuid

import pytest

from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.hiring_service import HiringService
from src.business_services.hiring.profile_check_service import ProfileCheckService
from src.business_services.hiring.tool_access_service import ToolAccessService
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.programme_settings import ProgrammeSettings
from src.infra_services.paperclip_service import PaperclipService
from src.models.hiring_models import ConnectionKeyType
from src.models.ledger_models import LedgerEntryType
from tests._helpers.live_container import live_container


@pytest.mark.req("HIR-05")
async def test_an_extra_tool_is_removed_and_recorded() -> None:
    async with live_container() as container:
        paperclip = container.get(PaperclipService)
        loaded = container.get(HiringManifestService).load()
        hired = await container.get(HiringService).hire_agents(loaded)
        agent_ids = {a.persona: a.agent_id for a in hired.agents}
        access = await container.get(ToolAccessService).register(loaded, agent_ids)
        mandate_id = access.connections[ConnectionKeyType.MANDATE]
        handoff = next(
            e for e in await paperclip.connection_catalog(mandate_id) if e.tool_name == "handoff"
        )
        coordinator = agent_ids["delivery-coordinator"]
        probe_key = f"g3-drift-probe-{uuid.uuid4().hex[:8]}"
        probe = await paperclip.create_profile(
            {
                "profileKey": probe_key,
                "name": probe_key,
                "defaultAction": "deny",
                "entries": [
                    {
                        "selectorType": "catalog_entry",
                        "effect": "include",
                        "connectionId": mandate_id,
                        "catalogEntryId": handoff.id,
                    }
                ],
            }
        )
        try:
            await paperclip.bind_profile(probe.id, coordinator)
            widened = await paperclip.effective_tools(coordinator)
            assert "handoff" in {t.tool_name for t in widened.allowed_tools}

            report = await container.get(ProfileCheckService).check(
                loaded, agent_ids, access.connections
            )
            assert report.causes == ()
            assert f"delivery-coordinator: unbound {probe_key}" in report.removed
            assert (await paperclip.effective_tools(coordinator)).allowed_tools == []
            entries = await container.get(LedgerService).programme_entries(
                ProgrammeSettings.get_instance().name
            )
            assert any(
                e.entry_type is LedgerEntryType.PROFILE_DRIFT_REMOVED
                and f"delivery-coordinator: unbound {probe_key}" in str(e.payload["removed"])
                for e in entries
            )
        finally:
            # The probe is deleted, not archived, so no probe profile is left in the company.
            await paperclip.delete_profile(probe.id)
            assert probe.id not in {p.id for p in await paperclip.tool_profiles()}
