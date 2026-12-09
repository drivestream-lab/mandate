"""Applies the persona override layer (HIR-02, D5) through Paperclip's instruction bundle: the
write carries the base hash it read, so a concurrent edit is refused, and each applied override is
recorded with the entry file's hash before and after. The pin is never edited."""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.hiring.hire_stamp import hire_stamp
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.programme_settings import ProgrammeSettings
from src.engine.hiring.persona_rules import ENTRY_FILE, content_hash, instructions_for
from src.engine.ledger.idempotency_key import idempotency_key
from src.infra_services.paperclip_service import PaperclipError, PaperclipService
from src.models.hiring_models import LoadedManifest, OverrideResult
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType


class OverrideNotHeldError(PaperclipError):
    """Paperclip holds other text than Mandate wrote."""


class PersonaOverrideService(BaseBusinessService):
    @inject
    def __init__(self, paperclip: PaperclipService, ledger: LedgerService) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._ledger = ledger
        self._programme = ProgrammeSettings.get_instance().name

    async def apply(self, loaded: LoadedManifest, persona: str, agent_id: str) -> OverrideResult:
        wanted = instructions_for(loaded, persona)
        held = await self._paperclip.instructions_file(agent_id, ENTRY_FILE)
        before = held.content_hash
        if before == content_hash(wanted):
            return OverrideResult(
                persona=persona,
                agent_id=agent_id,
                hash_before=before,
                hash_after=before,
                changed=False,
            )
        written = await self._paperclip.write_instructions_file(
            agent_id, ENTRY_FILE, wanted, before
        )
        if written.content_hash != content_hash(wanted):
            raise OverrideNotHeldError(f"{persona}: Paperclip holds {written.content_hash}")
        result = OverrideResult(
            persona=persona,
            agent_id=agent_id,
            hash_before=before,
            hash_after=written.content_hash,
            changed=True,
        )
        await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(
                    self._programme,
                    None,
                    persona,
                    1,
                    f"persona-override-{before[:16]}-{written.content_hash[:16]}",
                ),
                entry_type=LedgerEntryType.PERSONA_OVERRIDE_APPLIED,
                programme=self._programme,
                actor="mandate",
                version_stamp=hire_stamp(loaded.manifest_hash),
                payload={
                    "persona": persona,
                    "agent_id": agent_id,
                    "file": ENTRY_FILE,
                    "hash_before": before,
                    "hash_after": written.content_hash,
                },
            )
        )
        return result
