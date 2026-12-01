"""The start-up wiring check: a deployment missing a service refuses to start (ER-09).

`verify_wiring` resolves every service the running app needs from the real container, builds
objects only and connects to nothing. A service that cannot be built, a gate check without its
REVIEWERS service, or an enforcement profile other than `mandate` stops the start with one error
naming each fault, so a half-wired deployment never polls a gate or answers a request.
"""

from collections.abc import Mapping, Sequence

from injector import Injector
from pydantic import ValidationError

from src.business_services.gates.gate_decision_check_service import GateDecisionCheckService
from src.business_services.gates.gate_opening_service import GateOpeningService
from src.business_services.gates.non_merge_decision_service import NonMergeDecisionService
from src.business_services.gates.reviewers_scope_service import ReviewersScopeService
from src.business_services.gates.reviewers_service import ReviewersService
from src.business_services.gates.sealed_call_service import SealedCallService
from src.business_services.gates.signoff_service import SignoffService
from src.business_services.gates.signoff_voiding_service import SignoffVoidingService
from src.business_services.github.issue_copy_service import IssueCopyService
from src.business_services.intake.outline_intake_service import OutlineIntakeService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeReadinessService,
)
from src.business_services.readiness.readiness_service import ReadinessService
from src.business_services.roles.role_service import RoleService
from src.business_services.release.merge_service import MergeService
from src.business_services.release.unguarded_merge_sweep_service import (
    UnguardedMergeSweepService,
)
from src.business_services.runner.assignment_watch_service import AssignmentWatchService
from src.business_services.runner.gate_resume_service import GateResumeService, StepStarter
from src.business_services.runner.step_runner_service import StepRunnerService
from src.business_services.runner.walking_skeleton_runner_service import (
    WalkingSkeletonRunnerService,
)
from src.configs.runner_settings import RunnerSettings
from src.infra_services.attestation_service import AttestationService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.models.reviewers_models import EnforcementProfileType
from src.models.wiring_models import WiringReport

REQUIRED_SERVICES: tuple[type[object], ...] = (
    PaperclipService,
    GitHubAppService,
    AttestationService,
    LedgerAppendService,
    SealedCallService,
    MergeService,
    UnguardedMergeSweepService,
    GateOpeningService,
    NonMergeDecisionService,
    RoleService,
    ReviewersScopeService,
    ReviewersService,
    SignoffService,
    SignoffVoidingService,
    GateDecisionCheckService,
    ProgrammeReadinessService,
    IssueCopyService,
    StepRunnerService,
    StepStarter,
    GateResumeService,
    OutlineIntakeService,
    ReadinessService,
    AssignmentWatchService,
    WalkingSkeletonRunnerService,
)
"""Every service the app or the worker runs. A new one is added here when it is bound."""


class WiringError(RuntimeError):
    """The deployment is not wired; the process must not start."""

    def __init__(self, faults: Sequence[str]) -> None:
        super().__init__("not wired, refusing to start: " + "; ".join(faults))
        self.faults = tuple(faults)


def _cause(error: Exception) -> str:
    """The error's class, and for a settings error the fields at fault (never their values)."""
    if isinstance(error, ValidationError):
        fields = ", ".join(f"{'.'.join(map(str, e['loc']))} ({e['type']})" for e in error.errors())
        return f"{type(error).__name__}: {fields}"
    return type(error).__name__


def gate_check_faults(reviewers_held: bool, profile: EnforcementProfileType) -> tuple[str, ...]:
    """What is wrong with the gate check's REVIEWERS wiring; nothing under `mandate` with it held."""
    faults: list[str] = []
    if not reviewers_held:
        faults.append("GateDecisionCheckService holds no ReviewersService")
    if profile is not EnforcementProfileType.MANDATE:
        faults.append(f"GateDecisionCheckService profile is {profile}, not mandate")
    return tuple(faults)


def settings_faults(
    poll_issue_ids: Sequence[str], outline_leads: Sequence[str], outline_holders: Sequence[str]
) -> tuple[str, ...]:
    """What is wrong with the runner's settings: nothing to run, or one person on both sides of an
    outline (the lead could accept their own outline). Ids are named, never other values."""
    faults: list[str] = []
    if not poll_issue_ids:
        faults.append("RUNNER_POLL_ISSUE_IDS is empty: nothing is configured to run")
    both = sorted(set(outline_leads) & set(outline_holders))
    if both:
        faults.append(f"RUNNER_OUTLINE_LEADS and RUNNER_OUTLINE_HOLDERS share {', '.join(both)}")
    return tuple(faults)


def unresolved_faults(outcomes: Mapping[str, Exception | None]) -> tuple[str, ...]:
    """One fault per service whose resolution raised."""
    return tuple(f"{name} cannot be resolved ({_cause(e)})" for name, e in outcomes.items() if e)


def verify_wiring(container: Injector) -> WiringReport:
    """Resolve every required service from the container; raise WiringError if any fault."""
    outcomes: dict[str, Exception | None] = {}
    check: GateDecisionCheckService | None = None
    for service in REQUIRED_SERVICES:
        try:
            resolved = container.get(service)
            outcomes[service.__name__] = None
            if isinstance(resolved, GateDecisionCheckService):
                check = resolved
        except Exception as error:
            outcomes[service.__name__] = error
    faults = list(unresolved_faults(outcomes))
    if check is not None:
        faults.extend(gate_check_faults(check.holds_reviewers, check.profile))
    runner = RunnerSettings.get_instance()
    faults.extend(
        settings_faults(runner.poll_issue_ids, runner.outline_leads, runner.outline_holders)
    )
    if faults or check is None:
        raise WiringError(faults)
    return WiringReport(
        resolved=tuple(outcomes), reviewers_held=check.holds_reviewers, profile=check.profile
    )
