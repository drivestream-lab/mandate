"""Shared pieces of the outline intake journeys: the intake service on the real stack, an outline
that meets the standard, and a way to have the decision owner answer."""

from src.business_services.intake.outline_intake_service import (
    IntakeWiring,
    OutlineIntakeService,
    outline_question_id,
)
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeReadinessService,
)
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.business_services.github.issue_copy_service import IssueCopyService
from src.business_services.runner.gate_resume_service import GateResumeService
from src.business_services.runner.step_runner_service import StepRunnerService, StepWiring
from src.engine.intake.outline_rules import outline_digest
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.intake_models import OutlineIntakeResult, OutlineSubmission
from src.models.ledger_models import DecisionRecord, LedgerEntryType
from tests.journeys.hire_a_role.support import role_service
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, Services

LEAD = "programme-lead"
SECTIONS = (
    "Problem",
    "Users",
    "Outcome",
    "Out of scope",
    "Success measure",
    "Job",
    "Actors",
    "Non goals",
)


def outline(title: str = "Follow feed", without: tuple[str, ...] = ()) -> str:
    """An outline with every section the standard asks for, minus the ones named."""
    parts = [f"# {title}\n"]
    for name in SECTIONS:
        if name not in without:
            parts.append(f"## {name}\n\nWhat the {name.lower()} is for {title}.\n")
    return "\n".join(parts)


def submission(text: str, submitter: str = LEAD) -> OutlineSubmission:
    return OutlineSubmission(submitter=submitter, text=text)


def _runner(
    services: Services,
    postgres: PostgresService,
    paperclip: PaperclipService,
    access: GitHubRepositoryAccessService,
    holders: frozenset[str],
    issue_copies: IssueCopyService | None,
) -> StepRunnerService:
    return StepRunnerService(
        paperclip,
        postgres,
        WorkItemRepository(),
        ProgrammeReadinessService(paperclip, access),
        access,
        role_service(services),
        services.ledger,
        StepWiring(stamp=STAMP, holders=holders),
        issue_copies,
    )


def intake_service(
    services: Services,
    postgres: PostgresService,
    paperclip: PaperclipService,
    access: GitHubRepositoryAccessService,
    board_user: BoardUser,
    leads: frozenset[str] = frozenset({LEAD}),
    holders: frozenset[str] | None = None,
    issue_copies: IssueCopyService | None = None,
    resume: GateResumeService | None = None,
) -> OutlineIntakeService:
    """The intake service; the decision owners default to the board user, who answers questions."""
    holders = frozenset({board_user.user_id}) if holders is None else holders
    return OutlineIntakeService(
        postgres,
        services.ledger,
        services.repository,
        services.non_merge,
        ProgrammeReadinessService(paperclip, access),
        access,
        _runner(services, postgres, paperclip, access, holders, issue_copies),
        paperclip,
        WorkItemRepository(),
        IntakeWiring(leads=leads, holders=holders, stamp=STAMP),
        resume,
    )


def answer(
    board_user: BoardUser,
    asked: OutlineIntakeResult,
    text: str,
    option: str,
    as_if_for: str | None = None,
) -> None:
    """The board user answers the outline's question in Paperclip; `as_if_for` answers it under
    another outline's question id."""
    assert asked.issue_id is not None and asked.question_id is not None
    board_user.answer(
        asked.issue_id,
        asked.question_id,
        outline_question_id(outline_digest(as_if_for or text)),
        option,
    )


async def records(services: Services, role_prefix: str) -> list[DecisionRecord]:
    """The decisions the ledger holds under roles that start with the prefix, oldest first."""
    async with services.postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    found = [
        DecisionRecord.model_validate(e.payload)
        for e in entries
        if e.entry_type == LedgerEntryType.DECISION
    ]
    return [r for r in found if r.role.startswith(role_prefix)]
