"""Finds the work item a pull request belongs to, from the ledger's record of it (design
w2-r6b-gate-wiring 3.8). Never from labels, never from the pull request's text: only the head
branch's id is read, to look the item up, and the item's own pin and visits decide the rest."""

from dataclasses import dataclass
from uuid import UUID

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.lane.decision_service import DECISION_STEP_PREFIX
from src.business_services.lane.pin_service import LanePinService
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.gates.merge_gate_rules import detect_gates
from src.infra_services.postgres_service import PostgresService
from src.models.assignment_watch_models import ASSIGN_OPTION, ASSIGNMENT_ROLE
from src.models.contract_models import PinnedContract
from src.models.gate_models import PullRequestRef
from src.models.lane_models import LaneState
from src.models.ledger_models import DecisionRecord, LedgerEntryType
from src.models.signoff_models import MANDATE_ACTOR


@dataclass(frozen=True)
class GateItem:
    """The item a pull request is the gate of: its pin, its walk state, and the one gate."""

    pin: PinnedContract
    state: LaneState
    gate: str


class GateItemService(BaseBusinessService):
    @inject
    def __init__(
        self,
        postgres: PostgresService,
        items: WorkItemRepository,
        pins: LanePinService,
        ledger: LedgerRepository,
    ) -> None:
        super().__init__()
        self._postgres = postgres
        self._items = items
        self._pins = pins
        self._ledger = ledger

    async def producers(self, work_item_id: str) -> frozenset[str]:
        """Every agent the ledger shows a step of the work item assigned to, and every author of
        one of its artifacts. A decision issue is not a hop that produced the change."""
        prefix = f"{work_item_id}:"
        found: set[str] = set()
        async with self._postgres.get_session() as session:
            entries = await self._ledger.read_all(session)
            artifacts = await self._items.artifacts(session, UUID(work_item_id))
        for entry in entries:
            if entry.entry_type != LedgerEntryType.DECISION:
                continue
            record = DecisionRecord.model_validate(entry.payload)
            if (
                record.actor == MANDATE_ACTOR
                and record.role == ASSIGNMENT_ROLE
                and record.target_version.startswith(prefix)
                and record.choice.startswith(f"{ASSIGN_OPTION}:")
                and not record.target_version.removeprefix(prefix).startswith(DECISION_STEP_PREFIX)
            ):
                found.add(record.choice.removeprefix(f"{ASSIGN_OPTION}:"))
        found.update(item.author for item in artifacts)
        return frozenset(found)

    async def for_pull(
        self, ref: PullRequestRef, head_ref: str | None, base_ref: str
    ) -> GateItem | None:
        """The item and gate of this pull request, or None when there is not exactly one gate:
        no ledger item, a head branch that is not `{kind}/{id}`, a pull request the item did not
        open, or a gate that does not merge into the base."""
        if head_ref is None or "/" not in head_ref:
            return None
        async with self._postgres.get_session() as session:
            stored = await self._items.lane_by_initiative(session, head_ref.split("/", 1)[1])
        if stored is None or stored.state.pr_number != ref.number:
            return None
        state = stored.state
        if state.meta_repo != ref.repo or state.branch != head_ref:
            return None
        pin = await self._pins.contract_at(
            state.skills_repo, stored.contract_tag, stored.contract_commit
        )
        gates = detect_gates(pin, base_ref, head_ref, state.visits)
        return GateItem(pin=pin, state=state, gate=gates[0]) if len(gates) == 1 else None
