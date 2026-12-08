"""Shared pieces of the sign-a-gate journeys: the services wired as the container wires them."""

from src.business_services.gates.gate_decision_check_service import GateDecisionCheckService
from src.business_services.gates.non_merge_decision_service import NonMergeDecisionService
from src.business_services.gates.reviewers_service import ReviewersService
from src.business_services.gates.signoff_service import SignoffService
from src.business_services.gates.signoff_voiding_service import SignoffVoidingService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import BriefOption, GateBrief, GateClassType
from src.models.kernel_models import NamedVersion, VersionStamp
from src.models.ledger_models import EvidenceReference
from src.models.reviewers_models import EnforcementProfileType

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
    """The gate services over one database."""

    def __init__(
        self, postgres: PostgresService, reviewers: ReviewersService | None = None
    ) -> None:
        repository = LedgerRepository()
        ledger = LedgerAppendService(postgres, repository)
        self.signoffs = SignoffService(ledger)
        self.check = GateDecisionCheckService(
            self.signoffs,
            SignoffVoidingService(ledger),
            reviewers,
            EnforcementProfileType.MANDATE if reviewers else EnforcementProfileType.GITHUB,
        )
        self.non_merge = NonMergeDecisionService(ledger)
        self.ledger = ledger
        self.repository = repository
        self.postgres = postgres

    async def decisions_by(self, actor: str) -> int:
        """How many decisions the ledger holds from this actor (Mandate's own records are its own)."""
        async with self.postgres.get_session() as session:
            entries = await self.repository.read_all(session)
        return len(
            [e for e in entries if e.entry_type == "decision" and e.payload.get("actor") == actor]
        )

    async def entry_types(self) -> list[str]:
        async with self.postgres.get_session() as session:
            return [e.entry_type for e in await self.repository.read_all(session)]


def review_brief(head_sha: str) -> GateBrief:
    return GateBrief(
        gate_class=GateClassType.VERIFICATION,
        title="Technical review of the spec",
        what_is_decided="Whether the spec is technically sound",
        options=(
            BriefOption(option_id="approve", description="Sound", impact="Work continues"),
            BriefOption(
                option_id="request_changes", description="Not sound", impact="Spec is revised"
            ),
        ),
        recommendation="approve",
        recommendation_reason="The spec follows the design",
        head_sha=head_sha,
        evidence=(EvidenceReference(kind="ci", reference="run 1", digest="c" * 64),),
        after_signoff="Work continues either way",
    )
