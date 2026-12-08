"""The start-up wiring check: the app and the worker refuse to start on a bad wiring.

Every kept service is bound explicitly in `src/di/modules/` and the container is built without
auto-binding, so a service nobody bound cannot be built by accident. `verify_wiring` builds each
service a process needs, from the container, and checks that it is the one that was meant. A
service that is missing, cannot be built (for example its settings are absent or invalid), or is
bound to something else is named in the error, and the process does not start. Nothing is
defaulted.
"""

from collections.abc import Sequence
from typing import Protocol
from enum import StrEnum

from injector import Injector
from pydantic_settings import BaseSettings as PydanticBaseSettings

from src.business_services.fleet.fleet_onboarding_service import FleetOnboardingService
from src.business_services.gates.gate_decision_check_service import GateDecisionCheckService
from src.business_services.gates.gate_facts_reader import GateFactsReader, PinTreeProvider
from src.business_services.gates.gate_item_service import GateItemService
from src.business_services.gates.gate_opening_service import GateOpeningService
from src.business_services.gates.merge_gate_service import MergeGateService
from src.business_services.gates.outside_content_service import OutsideContentService
from src.business_services.gates.sealed_call_service import SealedCallService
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
from src.engine.kernel.clock import Clock
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.desk_service import DeskService
from src.business_services.lane.pin_scripts import PinScripts
from src.engine.gates.gate_sign_rules import startup_permission_problems
from src.infra_services.github_app_service import GitHubError
from src.infra_services.gate_checkout_service import GateCheckoutService
from src.infra_services.pin_scripts_service import SubprocessPinScripts
from src.infra_services.pin_tree_service import PinTreeService
from src.infra_services.github_forge_service import GitHubForgeService
from src.configs.fleet_settings import FleetSettings
from src.configs.github_app_settings import GitHubAppSettings
from src.configs.settings_presence import none_of_it_set
from src.logging import get_logger
from src.infra_services.temporal_lane_client_service import TemporalLaneClient
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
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
    (PostgresService, PostgresService),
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
    (SealedCallService, SealedCallService),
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
    (DeskService, DeskService),
    (PinScripts, SubprocessPinScripts),
    (PinTreeService, PinTreeService),
    (RepositoryAccess, GitHubRepositoryAccessService),
    (OutsideContentService, OutsideContentService),
    (GateOpeningService, GateOpeningService),
    (PinTreeProvider, PinTreeService),
    (GateCheckoutService, GateCheckoutService),
    (GateItemService, GateItemService),
    (GateFactsReader, GateFactsReader),
    (GateDecisionCheckService, GateDecisionCheckService),
    (MergeGateService, MergeGateService),
    (RoleService, RoleService),
    (ForgeService, ForgeService),
    (DecisionService, DecisionService),
    (CoordinatorBindingService, CoordinatorBindingService),
    (LanePinService, LanePinService),
    (AgentOutputService, AgentOutputService),
    (AgentRoster, FleetRoster),
    (StepService, StepService),
    (PrdGateService, PrdGateService),
    (LaneService, LaneService),
    (ProgrammeFromMetaService, ProgrammeFromMetaService),
    (ProgrammeReadinessService, ProgrammeReadinessService),
    (FleetOnboardingService, FleetOnboardingService),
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


class InitialisedClient(Protocol):
    """A client that must be opened before a route may use it."""

    @property
    def is_initialised(self) -> bool: ...

    async def initialize(self) -> None: ...

    async def close(self) -> None: ...


API_CLIENTS: tuple[tuple[type[InitialisedClient], type[PydanticBaseSettings]], ...] = (
    (GitHubAppService, GitHubAppSettings),
    (PaperclipProvisioningService, FleetSettings),
)
API_CLIENT_TYPES: tuple[type[InitialisedClient], ...] = tuple(client for client, _ in API_CLIENTS)
"""The clients the API's routes use (the programmes route reads the meta repo through GitHub and
enrols through the provisioner). The API opens them in its lifespan, as the worker does for its own."""

logger = get_logger()


async def initialize_api_clients(injector: Injector) -> tuple[str, ...]:
    """Open every API client that is configured; return the names of those that are not.

    A client none of whose settings is set, or whose credential file is not there, is left closed and
    named (a route that needs it fails, and the start-up says so); a client that is configured and
    readable but refused (an unrecognised release, an unreachable service) stops the start."""
    unconfigured: list[str] = []
    for client_type, settings_type in API_CLIENTS:
        try:
            client = injector.get(client_type)
        except Exception as error:
            if not none_of_it_set(error, settings_type):
                raise  # half-set settings are a mistake; the error names the missing fields
            logger.warning(
                "API client not configured; routes that need it will fail",
                client=client_type.__name__,
            )
            unconfigured.append(client_type.__name__)
            continue
        try:
            await client.initialize()
        except OSError as error:
            # A credential file that is not there (the deploy stack has none): the API still
            # serves what needs no client, and the start-up says which client is closed and why.
            logger.error(
                "API client cannot be opened; routes that need it will fail",
                client=client_type.__name__,
                error=str(error),
            )
            unconfigured.append(client_type.__name__)
    return tuple(unconfigured)


def verify_api_clients(injector: Injector, unconfigured: Sequence[str]) -> None:
    """Fail the start when a configured API client is not open."""
    problems = [
        f"{client_type.__name__} is configured but was not initialised"
        for client_type in API_CLIENT_TYPES
        if client_type.__name__ not in unconfigured and not injector.get(client_type).is_initialised
    ]
    if problems:
        raise WiringError(problems)


async def close_api_clients(injector: Injector) -> None:
    for client_type in reversed(API_CLIENT_TYPES):
        try:
            await injector.get(client_type).close()
        except Exception as error:  # a client that never built has nothing to close
            logger.warning("API client not closed", client=client_type.__name__, error=str(error))


async def check_app_permissions(injector: Injector, scope: WiringScopeType) -> None:
    """Stop the process when a configured App lacks a permission the design needs (design 3.11).

    The API holds the gate App only; the worker holds both. An App that is not configured is left
    to the routes that need it; the other App's permissions are still judged. A reading that
    fails is a problem, never a pass."""
    gate_app = injector.get(GitHubAppService)
    forge_app = injector.get(GitHubForgeService) if scope is WiringScopeType.WORKER else None
    unreadable: list[str] = []
    granted: dict[str, dict[str, str] | None] = {"forge": None, "gate": None}
    for name, client in (("gate", gate_app), ("forge", forge_app)):
        if client is None or not client.is_initialised:
            continue
        try:
            granted[name] = await client.installation_permissions()
        except (GitHubError, OSError):
            unreadable.append(name)
    problems = startup_permission_problems(granted["forge"], granted["gate"], unreadable)
    if problems:
        raise WiringError(list(problems))
