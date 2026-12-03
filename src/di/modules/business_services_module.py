"""Business services DI module: every kept business service, bound explicitly."""

from injector import Binder, Module, provider, singleton

from src.business_services.fleet.fleet_onboarding_service import FleetOnboardingService
from src.business_services.gates.gate_decision_check_service import GateDecisionCheckService
from src.business_services.gates.gate_opening_service import GateOpeningService
from src.business_services.gates.non_merge_decision_service import NonMergeDecisionService
from src.business_services.gates.outside_content_service import OutsideContentService
from src.business_services.gates.reviewers_scope_service import ReviewersScopeService
from src.business_services.gates.reviewers_service import ReviewersService
from src.business_services.gates.sealed_call_service import SealedCallService
from src.business_services.gates.signoff_service import SignoffService
from src.business_services.gates.signoff_voiding_service import SignoffVoidingService
from src.business_services.lane.decision_service import DecisionService
from src.business_services.fleet.coordinator_binding_service import CoordinatorBindingService
from src.business_services.lane.forge_service import ForgeService
from src.business_services.lane.lane_service import LaneService
from src.business_services.lane.output_service import AgentOutputService
from src.business_services.lane.pin_service import LanePinService
from src.business_services.lane.prd_gate_service import PrdGateService
from src.business_services.lane.roster import AgentRoster, FleetRoster
from src.business_services.lane.step_service import StepService
from src.business_services.lane.work_item_query_service import WorkItemQueryService
from src.business_services.inbound.inbound_event_service import InboundEventService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.outbox.outbox_dispatch_service import (
    OutboxDispatchService,
    OutboxTransport,
)
from src.business_services.programmes.programme_from_meta_service import (
    ProgrammeFromMetaService,
    RepositoryAccess,
)
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeReadinessService,
)
from src.business_services.release.evidence_verification_service import (
    EvidenceVerificationService,
)
from src.business_services.readiness.readiness_facts_service import ReadinessFactsService
from src.business_services.release.merge_service import MergeService
from src.business_services.release.unguarded_merge_sweep_service import (
    UnguardedMergeSweepService,
)
from src.business_services.roles.role_service import RoleService
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.database.postgres.repository.outbox.outbox_repository import OutboxRepository
from src.engine.kernel.clock import Clock
from src.models.kernel_models import VersionStamp
from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.infra_services.unwired_outbox_transport_service import UnwiredOutboxTransportService


class BusinessServicesModule(Module):
    """Every service a deployment keeps is bound here; nothing relies on auto-binding."""

    def configure(self, binder: Binder) -> None:
        binder.bind(LedgerAppendService, to=LedgerAppendService, scope=singleton)
        binder.bind(InboundEventService, to=InboundEventService, scope=singleton)
        binder.bind(OutboxTransport, to=UnwiredOutboxTransportService, scope=singleton)
        binder.bind(SignoffService, to=SignoffService, scope=singleton)
        binder.bind(SignoffVoidingService, to=SignoffVoidingService, scope=singleton)
        binder.bind(SealedCallService, to=SealedCallService, scope=singleton)
        binder.bind(OutsideContentService, to=OutsideContentService, scope=singleton)
        binder.bind(GateOpeningService, to=GateOpeningService, scope=singleton)
        binder.bind(NonMergeDecisionService, to=NonMergeDecisionService, scope=singleton)
        binder.bind(ReviewersScopeService, to=ReviewersScopeService, scope=singleton)
        binder.bind(ReviewersService, to=ReviewersService, scope=singleton)
        binder.bind(GateDecisionCheckService, to=GateDecisionCheckService, scope=singleton)
        binder.bind(EvidenceVerificationService, to=EvidenceVerificationService, scope=singleton)
        binder.bind(ReadinessFactsService, to=ReadinessFactsService, scope=singleton)
        binder.bind(MergeService, to=MergeService, scope=singleton)
        binder.bind(UnguardedMergeSweepService, to=UnguardedMergeSweepService, scope=singleton)
        binder.bind(RoleService, to=RoleService, scope=singleton)
        binder.bind(ForgeService, to=ForgeService, scope=singleton)
        binder.bind(DecisionService, to=DecisionService, scope=singleton)
        binder.bind(CoordinatorBindingService, to=CoordinatorBindingService, scope=singleton)
        binder.bind(LanePinService, to=LanePinService, scope=singleton)
        binder.bind(StepService, to=StepService, scope=singleton)
        binder.bind(PrdGateService, to=PrdGateService, scope=singleton)
        binder.bind(LaneService, to=LaneService, scope=singleton)
        binder.bind(WorkItemQueryService, to=WorkItemQueryService, scope=singleton)
        binder.bind(ProgrammeReadinessService, to=ProgrammeReadinessService, scope=singleton)

    @singleton
    @provider
    def agent_output(
        self, paperclip: PaperclipService, workspace: PaperclipProvisioningService
    ) -> AgentOutputService:
        return AgentOutputService(paperclip, workspace)

    @singleton
    @provider
    def agent_roster(self, fleet: FleetOnboardingService) -> AgentRoster:
        return FleetRoster(fleet)

    @singleton
    @provider
    def outbox_dispatch(
        self,
        postgres: PostgresService,
        repository: OutboxRepository,
        transport: OutboxTransport,
        clock: Clock,
    ) -> OutboxDispatchService:
        return OutboxDispatchService(postgres, repository, transport, clock)

    @singleton
    @provider
    def programme_from_meta(
        self, paperclip: PaperclipService, repositories: RepositoryAccess
    ) -> ProgrammeFromMetaService:
        return ProgrammeFromMetaService(paperclip, repositories)

    @singleton
    @provider
    def fleet_onboarding(
        self,
        provisioning: PaperclipProvisioningService,
        repositories: RepositoryAccess,
        ledger: LedgerAppendService,
        roles: RoleService,
        repository: FleetRepository,
        postgres: PostgresService,
    ) -> FleetOnboardingService:
        return FleetOnboardingService(
            provisioning, repositories, ledger, roles, repository, postgres, fleet_stamp()
        )


def fleet_stamp() -> VersionStamp:
    """The stamp on what the fleet enrolment writes; the contract is each programme's own pin."""
    return VersionStamp(
        contract="pinned-per-programme",
        block_versions=(),
        skills=(),
        rules="fleet-enrolment/1",
        agent_setup="fleet-catalogue",
        policy_revision="1",
        mandate_release="0.1.0",
    )
