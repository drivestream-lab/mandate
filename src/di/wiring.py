"""The start-up wiring check: the app and the worker refuse to start on a bad wiring.

Every kept service is bound explicitly in `src/di/modules/` and the container is built without
auto-binding, so a service nobody bound cannot be built by accident. `verify_wiring` builds each
service a process needs, from the container, and checks that it is the one that was meant. A
service that is missing, cannot be built (for example its settings are absent or invalid), or is
bound to something else is named in the error, and the process does not start. Nothing is
defaulted.
"""

from collections.abc import Sequence
from enum import StrEnum

from injector import Injector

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
from src.business_services.github.issue_copy_service import IssueCopyService
from src.business_services.lane.decision_service import DecisionService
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
from src.business_services.readiness.readiness_facts_service import ReadinessFactsService
from src.business_services.release.evidence_verification_service import (
    EvidenceVerificationService,
)
from src.business_services.release.merge_service import MergeService
from src.business_services.release.unguarded_merge_sweep_service import (
    UnguardedMergeSweepService,
)
from src.business_services.roles.role_service import RoleService
from src.business_services.runner.assignment_watch_service import AssignmentWatchService
from src.database.postgres.connection_manager import PostgresConnectionManager
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.database.postgres.repository.gates.gate_repository import GateRepository
from src.database.postgres.repository.inbound.inbound_event_repository import (
    InboundEventRepository,
)
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.outbox.outbox_repository import OutboxRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.database.redis.connection_manager import RedisConnectionManager
from src.engine.kernel.clock import Clock
from src.infra_services.attestation_service import AttestationService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.infra_services.temporal_lane_client_service import TemporalLaneClient
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.infra_services.redis_service import RedisService
from src.infra_services.system_clock_service import SystemClockService
from src.infra_services.telemetry_service import TelemetryService
from src.infra_services.unwired_outbox_transport_service import UnwiredOutboxTransportService
from src.models.assignment_watch_models import AssignmentWatchWiring, StallPolicy

WiredService = tuple[type[object], type[object]]
"""A service as the code asks for it, and what the container must build for it."""


class WiringScopeType(StrEnum):
    """Which process is checking: each needs a different set."""

    APP = "app"
    WORKER = "worker"


class WiringError(RuntimeError):
    """A kept service is missing or misconfigured; the process must not start."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("the wiring is wrong: " + "; ".join(self.problems))


APP_SERVICES: tuple[WiredService, ...] = (
    (PostgresConnectionManager, PostgresConnectionManager),
    (RedisConnectionManager, RedisConnectionManager),
    (PostgresService, PostgresService),
    (RedisService, RedisService),
    (TelemetryService, TelemetryService),
    (Clock, SystemClockService),
    (LedgerRepository, LedgerRepository),
    (GateRepository, GateRepository),
    (InboundEventRepository, InboundEventRepository),
    (OutboxRepository, OutboxRepository),
    (WorkItemRepository, WorkItemRepository),
    (FleetRepository, FleetRepository),
    (LedgerAppendService, LedgerAppendService),
    (InboundEventService, InboundEventService),
    (OutboxTransport, UnwiredOutboxTransportService),
    (OutboxDispatchService, OutboxDispatchService),
    (SignoffService, SignoffService),
    (SignoffVoidingService, SignoffVoidingService),
    (SealedCallService, SealedCallService),
    (UnguardedMergeSweepService, UnguardedMergeSweepService),
    (TemporalLaneClient, TemporalLaneClient),
    (WorkItemQueryService, WorkItemQueryService),
)
"""What the API process needs: the database, the ledger and the services that need nothing from
GitHub or Paperclip."""

WORKER_ONLY_SERVICES: tuple[WiredService, ...] = (
    (PaperclipService, PaperclipService),
    (PaperclipProvisioningService, PaperclipProvisioningService),
    (GitHubAppService, GitHubAppService),
    (GitHubForgeService, GitHubForgeService),
    (AttestationService, AttestationService),
    (RepositoryAccess, GitHubRepositoryAccessService),
    (OutsideContentService, OutsideContentService),
    (GateOpeningService, GateOpeningService),
    (NonMergeDecisionService, NonMergeDecisionService),
    (ReviewersScopeService, ReviewersScopeService),
    (ReviewersService, ReviewersService),
    (ReadinessFactsService, ReadinessFactsService),
    (GateDecisionCheckService, GateDecisionCheckService),
    (EvidenceVerificationService, EvidenceVerificationService),
    (MergeService, MergeService),
    (RoleService, RoleService),
    (ForgeService, ForgeService),
    (DecisionService, DecisionService),
    (LanePinService, LanePinService),
    (AgentOutputService, AgentOutputService),
    (AgentRoster, FleetRoster),
    (StepService, StepService),
    (PrdGateService, PrdGateService),
    (LaneService, LaneService),
    (ProgrammeFromMetaService, ProgrammeFromMetaService),
    (ProgrammeReadinessService, ProgrammeReadinessService),
    (FleetOnboardingService, FleetOnboardingService),
    (IssueCopyService, IssueCopyService),
    (AssignmentWatchWiring, AssignmentWatchWiring),
    (StallPolicy, StallPolicy),
    (AssignmentWatchService, AssignmentWatchService),
)
"""What the worker needs besides the app's set: the services that act on GitHub and Paperclip."""


def services_for(scope: WiringScopeType) -> tuple[WiredService, ...]:
    """The services a process of this scope must be able to build."""
    if scope is WiringScopeType.APP:
        return APP_SERVICES
    return APP_SERVICES + WORKER_ONLY_SERVICES


def verify_wiring(injector: Injector, scope: WiringScopeType) -> None:
    """Build every service of the scope from the container; raise WiringError naming each one that
    is missing, cannot be built, or is not what was meant."""
    problems: list[str] = []
    for wanted, expected in services_for(scope):
        try:
            built = injector.get(wanted)
        except Exception as error:  # any failure to build means the process must not start
            problems.append(f"{wanted.__name__} cannot be built: {type(error).__name__}: {error}")
            continue
        if type(built) is not expected:
            problems.append(
                f"{wanted.__name__} is {type(built).__name__}, expected {expected.__name__}"
            )
    if problems:
        raise WiringError(problems)
