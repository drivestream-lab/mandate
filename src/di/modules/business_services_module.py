"""Business service bindings."""

from injector import Binder, Module, singleton

from src.business_services.github_front.github_front_service import GitHubFrontService
from src.business_services.handoff.ask_service import AskService
from src.business_services.handoff.handoff_service import HandoffService
from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.persona_override_service import PersonaOverrideService
from src.business_services.hiring.hiring_service import HiringService
from src.business_services.hiring.programme_hire_service import ProgrammeHireService
from src.business_services.hiring.programme_service import ProgrammeService
from src.business_services.hiring.tool_access_service import ToolAccessService
from src.business_services.hiring.profile_check_service import ProfileCheckService
from src.business_services.hiring.readiness_service import ReadinessService
from src.business_services.handoff.step_check_service import StepCheckService
from src.business_services.health.health_service import HealthService
from src.business_services.intake.intake_service import IntakeService
from src.business_services.handoff.authorise_service import AuthoriseService
from src.business_services.handoff.handoff_review_service import HandoffReviewService
from src.business_services.handoff.step_commit_service import StepCommitService
from src.business_services.ledger.initiative_recorder import InitiativeRecorder
from src.business_services.routing.router_service import RouterService
from src.business_services.routing.step_recovery_service import StepRecoveryService
from src.business_services.ledger.ledger_service import LedgerService
from src.business_services.operator.operator_service import OperatorService
from src.business_services.operator.trigger_record_service import TriggerRecordService
from src.business_services.pin.pin_service import PinService


class BusinessServicesModule(Module):
    def configure(self, binder: Binder) -> None:
        binder.bind(PinService, scope=singleton)
        binder.bind(HealthService, scope=singleton)
        binder.bind(LedgerService, scope=singleton)
        binder.bind(TriggerRecordService, scope=singleton)
        binder.bind(StepCheckService, scope=singleton)
        binder.bind(HandoffService, scope=singleton)
        binder.bind(AskService, scope=singleton)
        binder.bind(GitHubFrontService, scope=singleton)
        binder.bind(OperatorService, scope=singleton)
        binder.bind(IntakeService, scope=singleton)
        binder.bind(InitiativeRecorder, scope=singleton)
        binder.bind(HandoffReviewService, scope=singleton)
        binder.bind(StepCommitService, scope=singleton)
        binder.bind(RouterService, scope=singleton)
        binder.bind(StepRecoveryService, scope=singleton)
        binder.bind(AuthoriseService, scope=singleton)
        binder.bind(HiringManifestService, scope=singleton)
        binder.bind(PersonaOverrideService, scope=singleton)
        binder.bind(HiringService, scope=singleton)
        binder.bind(ProgrammeHireService, scope=singleton)
        binder.bind(ProgrammeService, scope=singleton)
        binder.bind(ToolAccessService, scope=singleton)
        binder.bind(ProfileCheckService, scope=singleton)
        binder.bind(ReadinessService, scope=singleton)
