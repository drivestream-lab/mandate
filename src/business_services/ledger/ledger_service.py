"""The ledger as the rest of Mandate uses it: append an act once, read and check the chain."""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.database.postgres.repository.ledger_repository import LedgerRepository
from src.engine.ledger.hash_chain import seal_entry, verify_chain
from src.models.ledger_models import ChainVerification, LedgerEntryDraft, StoredLedgerEntry


class LedgerService(BaseBusinessService):
    @inject
    def __init__(self, repository: LedgerRepository) -> None:
        super().__init__()
        self._repository = repository

    async def record(self, draft: LedgerEntryDraft) -> StoredLedgerEntry:
        """The entry for the act: written once, however often the same key is recorded."""
        return await self._repository.append(draft, seal_entry)

    async def entries(self, initiative: str | None = None) -> list[StoredLedgerEntry]:
        return await self._repository.entries(initiative)

    async def programme_entries(self, programme: str) -> list[StoredLedgerEntry]:
        return await self._repository.programme_entries(programme)

    async def verify(self) -> ChainVerification:
        """Walk the whole chain and report anything wrong with it."""
        return verify_chain(await self._repository.entries())
