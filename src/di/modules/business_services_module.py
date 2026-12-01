"""Business services DI module: every service the running app uses is bound here, never left to
the injector's auto-binding, and `src.di.wiring.verify_wiring` checks the set at start."""

from injector import Binder, Module, singleton

from src.business_services.gates.gate_decision_check_service import GateDecisionCheckService
from src.business_services.gates.gate_opening_service import GateOpeningService
from src.business_services.gates.non_merge_decision_service import NonMergeDecisionService
from src.business_services.gates.outside_content_service import OutsideContentService
from src.business_services.gates.reviewers_scope_service import ReviewersScopeService
from src.business_services.gates.reviewers_service import ReviewersService
from src.business_services.gates.sealed_call_service import SealedCallService
from src.business_services.gates.signoff_service import SignoffService
from src.business_services.gates.signoff_voiding_service import SignoffVoidingService
from src.business_services.intake.outline_intake_service import OutlineIntakeService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeReadinessService,
)
from src.business_services.readiness.readiness_service import ReadinessService
from src.business_services.roles.role_service import RoleService
from src.business_services.release.evidence_verification_service import (
    EvidenceVerificationService,
)
from src.business_services.release.merge_service import MergeService
from src.business_services.release.unguarded_merge_sweep_service import (
    UnguardedMergeSweepService,
)
from src.business_services.runner.gate_resume_service import GateResumeService


class BusinessServicesModule(Module):
    def configure(self, binder: Binder) -> None:
        for service in (
            LedgerAppendService,
            SealedCallService,
            OutsideContentService,
            GateOpeningService,
            NonMergeDecisionService,
            RoleService,
            ReviewersScopeService,
            ReviewersService,
            SignoffService,
            SignoffVoidingService,
            GateDecisionCheckService,
            ProgrammeReadinessService,
            MergeService,
            UnguardedMergeSweepService,
            EvidenceVerificationService,
            GateResumeService,
            OutlineIntakeService,
            ReadinessService,
        ):
            binder.bind(service, to=service, scope=singleton)
