"""The persona override layer through Paperclip's instruction bundle, on the configured company's
product-manager agent (HIR-02): applied with a base hash, recorded with both hashes, a stale base
hash refused, and applying it again changes nothing."""

import pytest

from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.persona_override_service import PersonaOverrideService
from src.business_services.ledger.ledger_service import LedgerService
from src.engine.hiring.persona_rules import ENTRY_FILE, content_hash, instructions_for
from src.infra_services.paperclip_service import PaperclipRequestError, PaperclipService
from src.models.ledger_models import LedgerEntryType
from tests._helpers.live_container import live_container

_PERSONA = "product-manager"


async def _agent_id(paperclip: PaperclipService) -> str:
    for agent in await paperclip.agents():
        if agent.name.endswith(f" {_PERSONA}"):
            return agent.id
    raise AssertionError(f"no {_PERSONA} agent in the configured company")


@pytest.mark.req("HIR-02")
async def test_the_override_is_applied_with_a_base_hash_and_recorded() -> None:
    async with live_container() as container:
        paperclip = container.get(PaperclipService)
        loaded = container.get(HiringManifestService).load()
        overrides = container.get(PersonaOverrideService)
        agent_id = await _agent_id(paperclip)
        wanted = instructions_for(loaded, _PERSONA)

        first = await overrides.apply(loaded, _PERSONA, agent_id)
        held = await paperclip.instructions_file(agent_id, ENTRY_FILE)
        assert held.content == wanted
        assert first.hash_after == held.content_hash == content_hash(wanted)
        if first.changed:
            entries = await container.get(LedgerService).entries()
            recorded = [
                e
                for e in entries
                if e.entry_type is LedgerEntryType.PERSONA_OVERRIDE_APPLIED
                and e.payload.get("hash_after") == first.hash_after
            ]
            assert recorded and recorded[-1].payload["hash_before"] == first.hash_before
            assert recorded[-1].version_stamp.hiring_manifest_hash == loaded.manifest_hash

        again = await overrides.apply(loaded, _PERSONA, agent_id)
        assert not again.changed

        with pytest.raises(PaperclipRequestError) as refused:
            await paperclip.write_instructions_file(agent_id, ENTRY_FILE, wanted + "x", "0" * 64)
        assert refused.value.status_code in (409, 412, 422)
        assert (await paperclip.instructions_file(agent_id, ENTRY_FILE)).content == wanted
