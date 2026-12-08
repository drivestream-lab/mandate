"""Shared pieces of the gate journeys: the ledger over one database."""

from src.business_services.gates.gate_decision_check_service import GateDecisionCheckService
from src.business_services.gates.gate_facts_reader import GateFactsReader
from src.business_services.gates.gate_item_service import GateItemService
from src.business_services.lane.pin_service import LanePinService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.infra_services.gate_checkout_service import GateCheckoutService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.pin_scripts_service import SubprocessPinScripts
from src.infra_services.pin_tree_service import PinTreeService
from src.infra_services.postgres_service import PostgresService
from src.models.kernel_models import NamedVersion, VersionStamp
from src.models.ledger_models import StoredLedgerEntry

STAMP = VersionStamp(
    contract="1",
    block_versions=(NamedVersion(name="gate", version="1"),),
    skills=(NamedVersion(name="brief", version="1"),),
    rules="r1",
    agent_setup="a1",
    policy_revision="p1",
    mandate_release="0.1.0",
)


class Services:
    """The ledger over one database."""

    def __init__(self, postgres: PostgresService, github: GitHubAppService | None = None) -> None:
        self.repository = LedgerRepository()
        self.ledger = LedgerAppendService(postgres, self.repository)
        self.postgres = postgres
        if github is not None:
            items = GateItemService(
                postgres,
                WorkItemRepository(),
                LanePinService(GitHubRepositoryAccessService(github)),
                self.repository,
            )
            reader = GateFactsReader(
                SubprocessPinScripts(), PinTreeService(), GateCheckoutService()
            )
            self.check = GateDecisionCheckService(reader, self.ledger, items)

    async def decisions_by(self, actor: str) -> int:
        """How many decisions the ledger holds from this actor."""
        async with self.postgres.get_session() as session:
            entries = await self.repository.read_all(session)
        return len(
            [e for e in entries if e.entry_type == "decision" and e.payload.get("actor") == actor]
        )

    async def entry_types(self) -> list[str]:
        async with self.postgres.get_session() as session:
            return [e.entry_type for e in await self.repository.read_all(session)]

    async def gate_steps(self) -> list[StoredLedgerEntry]:
        async with self.postgres.get_session() as session:
            entries = await self.repository.read_all(session)
        return [e for e in entries if e.entry_type == "gate_step"]
