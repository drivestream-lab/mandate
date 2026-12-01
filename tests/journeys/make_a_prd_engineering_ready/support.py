"""Shared pieces of the readiness journeys: the pinned contract, a started work item with a valid
PRD, a hired principal engineer, and the service wired as the container wires it."""

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from src.business_services.programmes.programme_from_meta_service import RepositoryAccess
from src.business_services.readiness.readiness_service import ReadinessService, ReadinessWiring
from src.business_services.roles.role_service import RoleService
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.contract_models import PinnedContract
from src.models.ledger_models import DecisionRecord, LedgerEntryType
from src.models.paperclip_models import NewIssue, QuestionOption
from src.models.readiness_models import (
    Citation,
    CitationType,
    GroundedClaim,
    OutputType,
    ProductQuestion,
    ReadinessOutput,
)
from src.models.work_item_models import NewWorkItemArtifact, WorkItemStart
from tests.journeys.hire_a_role.support import (
    CONTRACT_COMMIT,
    candidate_agent,
    card_for,
    contract_roles,
    hire,
    proposal_for,
    role_service,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk

PRD_VERSION = "f" * 40
OPTIONS = (
    QuestionOption(id="all", label="Every follower"),
    QuestionOption(id="active", label="Only active followers"),
)


def _show(path: str) -> str:
    clone = Path(
        os.environ.get(
            "MANDATE_PRAYOG_SKILLS_DIR",
            str(Path.home() / "workspace" / "drivestream-lab" / "prayog-skills"),
        )
    )
    return subprocess.run(
        ["git", "-C", str(clone), "show", f"{CONTRACT_COMMIT}:{path}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def pinned_contract() -> PinnedContract:
    contract = parse_contract(_show("delivery-contract.yaml"))
    return PinnedContract(
        repo="prayog-skills",
        ref=contract.reference,
        commit=CONTRACT_COMMIT,
        contract=contract,
        workflow=parse_workflow(_show("workflow.yaml")),
    )


@dataclass
class Stage:
    """A readiness stage on a real stack: the service, a hired principal engineer, an issue."""

    service: ReadinessService
    services: Services
    work_item_id: UUID
    engineer: str
    issue_id: str
    pinned: PinnedContract
    postgres: PostgresService
    paperclip: PaperclipService
    access: RepositoryAccess

    def service_for(
        self, product_managers: frozenset[str], holders: frozenset[str]
    ) -> ReadinessService:
        return build_service(self.postgres, self.paperclip, self.access, product_managers, holders)


def build_service(
    postgres: PostgresService,
    paperclip: PaperclipService,
    access: RepositoryAccess,
    product_managers: frozenset[str],
    holders: frozenset[str],
) -> ReadinessService:
    services = Services(postgres)
    return ReadinessService(
        postgres,
        services.ledger,
        services.repository,
        role_service(services),
        WorkItemRepository(),
        paperclip,
        access,
        ReadinessWiring(product_managers=product_managers, hiring_holders=holders, stamp=STAMP),
    )


async def open_stage(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
    access: RepositoryAccess,
) -> Stage:
    """Hire a principal engineer for real, start a work item whose PRD is valid, file its issue."""
    services = Services(postgres)
    roles: RoleService = role_service(services)
    engineer = candidate_agent(desk, "Principal engineer candidate")
    choice = await hire(
        roles,
        proposal_for(engineer, card_for("principal-engineer")),
        contract_roles(),
        desk,
        paperclip,
        board_user,
        "hire",
    )
    assert choice == "hire"
    work_item_id = uuid4()
    items = WorkItemRepository()
    async with postgres.transaction() as session:
        await items.start(
            session,
            WorkItemStart(
                work_item_id=work_item_id,
                contract_tag="sdd-delivery/v3",
                contract_commit=CONTRACT_COMMIT,
            ),
        )
        await items.record_artifact(
            session,
            NewWorkItemArtifact(
                work_item_id=work_item_id,
                artifact_name="prd",
                path=f"docs/prd/{work_item_id}.md",
                author="pm-agent",
                contract_version="sdd-delivery/v3",
                schema_valid=True,
            ),
        )
    run = await paperclip.open_run(str(work_item_id), "readiness-issue")
    issue = await paperclip.create_issue(
        run, str(work_item_id), "readiness-issue", NewIssue(title=f"Readiness {work_item_id}")
    )
    pms = frozenset({board_user.user_id})
    return Stage(
        build_service(postgres, paperclip, access, pms, pms),
        services,
        work_item_id,
        engineer,
        issue.id,
        pinned_contract(),
        postgres,
        paperclip,
        access,
    )


def question(question_id: str, raiser: str) -> ProductQuestion:
    return ProductQuestion(
        question_id=question_id,
        question="Does fan-out go to all followers or only active ones?",
        scenario="A user with 10,000 followers posts",
        example="Only followers active this month are notified",
        recommendation="Only active followers",
        raiser=raiser,
        blocks=True,
        round=1,
    )


PROGRAMME_REPOS = frozenset({"mandate-sandbox-svc", "mandate-sandbox-meta"})
_CITED_REPO = "mandate-sandbox-svc"
_CITED_FILE = "README.md"


async def real_claims(access: RepositoryAccess) -> tuple[GroundedClaim, ...]:
    """A claim that cites a real file of a sandbox repo at its current commit."""
    commit = await access.resolve_commit(_CITED_REPO, "develop")
    text = await access.read_file(_CITED_REPO, _CITED_FILE, commit)
    return (
        GroundedClaim(
            statement="The service has a README",
            citations=(
                Citation(
                    type=CitationType.CODE,
                    repo=_CITED_REPO,
                    path=_CITED_FILE,
                    start_line=1,
                    end_line=max(1, len(text.splitlines())),
                    commit=commit,
                ),
            ),
        ),
    )


def unused_cited_claims() -> tuple[GroundedClaim, ...]:
    return (
        GroundedClaim(
            statement="No event table exists for follows",
            citations=(
                Citation(
                    type=CitationType.CODE,
                    repo="mandate-sandbox-svc",
                    path="src/models.py",
                    start_line=1,
                    end_line=20,
                    commit="c" * 40,
                ),
            ),
        ),
    )


def all_outputs(prd_version: str = PRD_VERSION) -> tuple[ReadinessOutput, ...]:
    return tuple(
        ReadinessOutput(
            type=kind,
            path=f"docs/readiness/{kind.value}.md",
            digest="b" * 64,
            prd_version=prd_version,
        )
        for kind in OutputType
    )


async def refusals(stage: Stage, work_item_id: UUID) -> list[str]:
    """The refusals the stage recorded for the item, as the ledger holds them."""
    async with stage.postgres.get_session() as session:
        entries = await stage.services.repository.read_all(session)
    found: list[str] = []
    for entry in entries:
        if entry.entry_type != LedgerEntryType.DECISION:
            continue
        record = DecisionRecord.model_validate(entry.payload)
        if record.role == f"readiness {work_item_id}" and record.choice == "refused":
            found.append(record.reasons[0])
    return found


async def new_issue(stage: Stage, name: str) -> str:
    """Another issue for the stage: Paperclip keeps one open question per issue."""
    step = f"readiness-{name}"
    run = await stage.paperclip.open_run(str(stage.work_item_id), step)
    issue = await stage.paperclip.create_issue(
        run, str(stage.work_item_id), step, NewIssue(title=f"Readiness {name} {stage.work_item_id}")
    )
    return issue.id
