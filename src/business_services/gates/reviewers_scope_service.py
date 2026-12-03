"""Builds what lets a hired role agent's decision count for REVIEWERS, from the programme.

Everything is read at the programme's pinned meta commit through the production repository
access, never from the pull request: the role to team binding (`delivery_roles` in the harness
config) and the role cards (`config/roles/{role}.yaml`). The agents that produced the change come
from the ledger (step assignments) and the work item's artifacts. Anything unreadable is an error
the check reports as a failure; nothing is defaulted.
"""

from uuid import UUID

from injector import inject
from pydantic import ValidationError

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.programmes.programme_from_meta_service import (
    PROGRAMME_CONFIG_PATH,
    RepositoryAccess,
    RepositoryAccessError,
)
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.gates.plain_yaml import mapping_of, read_plain_yaml
from src.engine.gates.reviewers_rules import ReviewersRefusal
from src.infra_services.postgres_service import PostgresService
from src.models.assignment_watch_models import ASSIGN_OPTION, ASSIGNMENT_ROLE
from src.models.gate_models import GateClassType
from src.models.ledger_models import DecisionRecord, LedgerEntryType
from src.models.reviewers_models import ReviewersProgramme, ReviewersScope
from src.models.role_models import RoleCard
from src.models.signoff_models import MANDATE_ACTOR

ROLES_FOLDER = "config/roles"


class ReviewersScopeService(BaseBusinessService):
    """Reads the programme's pinned configuration and ledger into a ReviewersScope."""

    @inject
    def __init__(
        self,
        repositories: RepositoryAccess,
        ledger_repository: LedgerRepository,
        work_items: WorkItemRepository,
        postgres: PostgresService,
        ledger: LedgerAppendService,
    ) -> None:
        super().__init__()
        self._repositories = repositories
        self._ledger_repository = ledger_repository
        self._work_items = work_items
        self._postgres = postgres
        self._ledger = ledger

    async def build(
        self, programme: ReviewersProgramme, gate_class: GateClassType
    ) -> ReviewersScope:
        """The scope at the programme's pinned commit; a refusal names what could not be read."""
        try:
            roles = await self._delivery_roles(programme)
            cards = [await self._card(programme, role) for role in sorted(roles)]
        except (RepositoryAccessError, ValidationError) as error:
            raise ReviewersRefusal(
                f"the programme's configuration cannot be read: {error}"
            ) from error
        return ReviewersScope(
            programme=programme.programme,
            role_teams=roles,
            cards=tuple(card for card in cards if card is not None),
            holders=programme.holders,
            gate_class=gate_class,
            producers=await self.producers(programme.work_item_id),
        )

    async def _delivery_roles(self, programme: ReviewersProgramme) -> dict[str, str]:
        text = await self._repositories.read_file(
            programme.meta_repo, PROGRAMME_CONFIG_PATH, programme.meta_commit
        )
        org = read_mapping(text, PROGRAMME_CONFIG_PATH).get("org")
        if not isinstance(org, str) or not org:
            raise ReviewersRefusal(f"{PROGRAMME_CONFIG_PATH} names no org")
        path = f"config/harness-{org}.yaml"
        harness = read_mapping(
            await self._repositories.read_file(programme.meta_repo, path, programme.meta_commit),
            path,
        )
        bound = mapping_of(harness.get("delivery_roles"))
        if not bound or not all(isinstance(team, str) and team for team in bound.values()):
            raise ReviewersRefusal(f"{path} has no usable delivery_roles")
        return {role: str(team) for role, team in bound.items()}

    async def _card(self, programme: ReviewersProgramme, role: str) -> RoleCard | None:
        """The role's card at the pin; a role with no card file has none (its agents cannot
        count), any other fault is an error."""
        path = f"{ROLES_FOLDER}/{role}.yaml"
        try:
            text = await self._repositories.read_file(
                programme.meta_repo, path, programme.meta_commit
            )
        except RepositoryAccessError as error:
            if "404" in str(error):
                return None
            raise
        return RoleCard.model_validate(read_mapping(text, path))

    async def producers(self, work_item_id: UUID) -> frozenset[str]:
        """Every agent the ledger shows a step of the work item assigned to, and every author of
        one of its artifacts."""
        prefix = f"{work_item_id}:"
        found: set[str] = set()
        async with self._postgres.get_session() as session:
            entries = await self._ledger_repository.read_all(session)
            artifacts = await self._work_items.artifacts(session, work_item_id)
        for entry in entries:
            if entry.entry_type != LedgerEntryType.DECISION:
                continue
            record = DecisionRecord.model_validate(entry.payload)
            assigned = record.choice.removeprefix(f"{ASSIGN_OPTION}:")
            if (
                record.actor == MANDATE_ACTOR
                and record.role == ASSIGNMENT_ROLE
                and record.target_version.startswith(prefix)
                and record.choice.startswith(f"{ASSIGN_OPTION}:")
                and not _is_decision_issue(record.target_version, prefix)
            ):
                found.add(assigned)
        found.update(item.author for item in artifacts)
        return frozenset(found)


DECISION_STEP_PREFIX = "decide-"
"""The step name of a decision issue: the deciding agent is assigned it, and a decision is not a
hop that produced the change, so it never makes the decider a producer of what it decides."""


def _is_decision_issue(target_version: str, prefix: str) -> bool:
    return target_version.removeprefix(prefix).startswith(DECISION_STEP_PREFIX)


def read_mapping(text: str, path: str) -> dict[str, object]:
    """One plain YAML mapping (no duplicate keys, anchors or tags), or a refusal naming the file."""
    document = read_plain_yaml(text)
    found = mapping_of(document.document)
    if document.problem is not None or found is None:
        raise ReviewersRefusal(f"{path} is not one plain YAML mapping")
    return found
