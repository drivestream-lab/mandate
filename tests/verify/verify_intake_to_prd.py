"""Live verify: from an outline to an accepted PRD, on the real sandbox repositories.

    python tests/verify/verify_intake_to_prd.py

Run from the repository root with MANDATE_JOURNEY_AUTHOR_TOKEN (mandate-builder) and
MANDATE_JOURNEY_SIGNER_TOKEN (mandate-challenger) set as in tests/journeys/README.md, as the
mandate-test App (the only App the sandbox ruleset takes mandate/gate-decision from), and without
KD's GitHub token. It brings up the journey stack (pinned Paperclip, Postgres, Temporal) and runs,
through Mandate's real services, three checks in this order:

1. Cleanup. What earlier waves left on the sandbox repositories is removed by pull requests that
   pass Mandate's v3 check at the closure gate: signed by mandate-challenger, merged by Mandate's
   App only after mandate/gate-decision succeeded on the signed head. Files already gone are
   skipped, so a second run opens nothing.
2. Intake to an accepted PRD. An outline lacking its success measure comes back naming the gap;
   resubmitted it is accepted, the initiative gets its id and one GitHub issue copy; the hired PM
   agent is assigned the write-prd step; the principal engineer raises a readiness question that
   only the PM answers in Paperclip; differences are confirmed and readiness finishes; the PRD
   pull request passes REVIEWERS (a hired role agent's recorded decision), the v3 attested signoff
   and mandate/gate-decision, and merges into develop. It is blocked until readiness has finished,
   and a push after the signoff relabels it prd/revised and reopens the gate. The run's PRD and
   readiness files are then removed through the closure gate too.
3. Hostile issue text reaches a gate's brief marked untrusted, and nothing in it is acted on.

Prints PASS and exits 0 only when every check holds. Nothing here is a fake: the text a role agent
would write is committed by the author App, and a hired agent's own decision is written to the
real ledger the way the REVIEWERS journeys do.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import base64  # noqa: E402
from dataclasses import dataclass  # noqa: E402
import time  # noqa: E402
from collections.abc import AsyncIterator, Sequence  # noqa: E402
from uuid import UUID  # noqa: E402

import pytest  # noqa: E402
import yaml  # noqa: E402
from pydantic import BaseModel, ConfigDict  # noqa: E402
from temporalio.client import Client  # noqa: E402

from src.business_services.gates.gate_decision_check_service import (  # noqa: E402
    ReadinessRequirement,
)
from src.business_services.gates.gate_opening_service import GateOpeningService  # noqa: E402
from src.business_services.gates.outside_content_service import (  # noqa: E402
    OutsideContentService,
)
from src.business_services.gates.sealed_call_service import SealedCallService  # noqa: E402
from src.business_services.github.issue_copy_service import IssueCopyService  # noqa: E402
from src.business_services.intake.outline_intake_service import (  # noqa: E402
    OutlineRefusedError,
)
from src.business_services.programmes.programme_from_meta_service import (  # noqa: E402
    ProgrammeFromMetaService,
)
from src.business_services.programmes.programme_readiness_service import (  # noqa: E402
    ProgrammeReadinessService,
)
from src.business_services.readiness.readiness_service import (  # noqa: E402
    ReadinessRefusedError,
)
from src.business_services.release.evidence_verification_service import (  # noqa: E402
    EvidenceVerificationService,
)
from src.business_services.release.merge_service import MergeService  # noqa: E402
from src.business_services.release.unguarded_merge_sweep_service import (  # noqa: E402
    UnguardedMergeSweepService,
)
from src.business_services.runner.gate_resume_service import (  # noqa: E402
    GateResumeService,
    resume_run_name,
)
from src.business_services.runner.step_runner_service import (  # noqa: E402
    StepRunnerService,
    StepWiring,
)
from src.business_services.runner.walking_skeleton_runner_service import (  # noqa: E402
    SkeletonWiring,
    WalkingSkeletonRunnerService,
)
from src.database.postgres.repository.gates.gate_repository import GateRepository  # noqa: E402
from src.database.postgres.repository.runner.work_item_repository import (  # noqa: E402
    WorkItemRepository,
)
from src.engine.gates.brief import render_role_brief  # noqa: E402
from src.engine.gates.reviewers_rules import agent_decision_key  # noqa: E402
from src.engine.gates.untrusted_rules import UNTRUSTED_MARK  # noqa: E402
from src.engine.gates.readiness_rules import readiness_key  # noqa: E402
from src.engine.intake.outline_rules import outline_gate  # noqa: E402
from src.engine.issue_copies.issue_copy_rules import marker  # noqa: E402
from src.infra_services.attestation_service import AttestationService  # noqa: E402
from src.infra_services.github_app_service import GitHubAppService  # noqa: E402
from src.infra_services.github_repository_access_service import (  # noqa: E402
    GitHubRepositoryAccessService,
)
from src.infra_services.paperclip_service import PaperclipService  # noqa: E402
from src.infra_services.postgres_service import PostgresService  # noqa: E402
from src.infra_services.temporal_step_starter_service import (  # noqa: E402
    TemporalStepStarterService,
)
from src.models.gate_models import (  # noqa: E402
    BriefOption,
    GateBrief,
    GateClassType,
    OutsideContentRequest,
    PullRequestRef,
    RoleBrief,
)
from src.models.intake_models import OutlineOutcomeType  # noqa: E402
from src.models.ledger_models import (  # noqa: E402
    EvidenceReference,
    LedgerEntryType,
    SealedCallRecord,
)
from src.models.paperclip_models import NewIssue  # noqa: E402
from src.models.programme_models import Programme  # noqa: E402
from src.models.readiness_models import Difference  # noqa: E402
from src.models.reviewers_models import ReviewersProgramme  # noqa: E402
from src.models.role_models import RoleCard  # noqa: E402
from src.models.ledger_models import RungType  # noqa: E402
from src.models.signoff_models import GateDecisionStateType, GateIdType, GateRule  # noqa: E402
from src.models.step_models import StepRunStateType, StepWorkflowResult  # noqa: E402
from src.models.workflow_activity_models import (  # noqa: E402
    SkeletonStageType,
    SkeletonWorkItem,
)
from src.models.work_item_models import WorkItemStateType  # noqa: E402
from tests.journeys.conftest import (  # noqa: E402,F401
    journey_stack,
    run_namespace,
    sandbox_github,
    test_app_credentials,
)
from tests.journeys.decide_blind_first.test_call_sealed_before_the_holder_sees_the_decision import (  # noqa: E402,E501
    app_postgres,
    throwaway_database,
)
from tests.journeys.hire_a_role.conftest import (  # noqa: E402,F401
    agent_host,
    board_user,
    desk,
    mandate_identity,
    paperclip,
)
from tests.journeys.hire_a_role.support import role_service  # noqa: E402
from tests.journeys.journey_support import (  # noqa: E402
    StackAddresses,
    SANDBOX_REPOS,
    AppCredentials,
    RunNamespace,
    SandboxGitHub,
    gate_app_refusal,
    repository_access_as_the_test_app,
    secrets_folder_for,
    selected_test_app,
)
from tests.journeys.make_a_prd_engineering_ready.support import (  # noqa: E402
    OPTIONS,
    PROGRAMME_REPOS,
    build_service,
    outputs_of,
    question,
    readiness_files,
    real_claims,
)
from tests.journeys.onboard_a_programme.conftest import role_agents  # noqa: E402,F401
from tests.journeys.outline_to_initiative.intake_support import (  # noqa: E402
    answer,
    intake_service,
    submission,
)
from tests.journeys.outline_to_initiative.support import (  # noqa: E402
    META_REPO,
    OWNER,
    result,
    role_cards,
    running_worker,
    signal_result,
    until,
)
from tests.journeys.release_a_wave.conftest import (  # noqa: E402,F401
    attestations,
    author_token,
    evidence_service,
    evidence_settings,
)
from tests.journeys.v3_signoff import ARTIFACT_PATH  # noqa: E402
from tests.journeys.release_a_wave.support import (  # noqa: E402
    SandboxPull,
    client,
    commit_parents,
    file_exists,
    open_pull,
    pull_state,
)
from tests.journeys.sign_a_gate.conftest import (  # noqa: E402,F401
    GATE_RULE,
    SIGNER_LOGIN,
    BoardUser,
    github_app,
    mandate_token,
    signer_token,
)
from tests.journeys.sign_a_gate.reviewers_support import (  # noqa: E402
    PROGRAMME,
    agent_decides,
    hired_agent,
    reviewers_services,
)
from tests.journeys.sign_a_gate.support import STAMP, ScriptedRole, Services  # noqa: E402
from tests.journeys.test_agents.conftest import AgentDesk  # noqa: E402
from tests.verify.sandbox_cleanup import (  # noqa: E402
    META,
    SVC,
    CleanupPlan,
    commit_cleanup,
    plan_cleanup,
)

__all__ = [
    "agent_host",
    "app_postgres",
    "attestations",
    "author_token",
    "board_user",
    "desk",
    "evidence_service",
    "evidence_settings",
    "github_app",
    "journey_stack",
    "mandate_identity",
    "mandate_token",
    "paperclip",
    "role_agents",
    "run_namespace",
    "sandbox_github",
    "signer_token",
    "test_app_credentials",
    "throwaway_database",
]

pytestmark = pytest.mark.gate_app_only

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
INTAKE = FIXTURES / "intake_to_prd"
PROGRAMME_CONFIG = FIXTURES / "onboard_a_programme" / "sandbox_meta_config" / "programme.yaml"
DECIDING_ROLE = "mandate-challenger"
LEAD = "programme-lead"
HOUSEKEEPING_ROLE = "housekeeping-decider"
INTENT_ROLE = "intent-decider"
CLOSURE = "closure"
PRD_GATE = "prd"
PRD_SIGNED_BY_CHALLENGER = GateRule(
    gate=GateIdType.PRD,
    branch="develop",
    rung=RungType.L2,
    holders=frozenset({SIGNER_LOGIN}),
    artifact_paths=(ARTIFACT_PATH,),
)
"""The PRD gate with the challenger as its holder, as the sandbox's own test gate configuration
has it: its signoff is on GitHub and the check records it, which the push below then voids."""
_GATES: dict[str, tuple[GateClassType, ...]] = {
    "intent-decider": (GateClassType.INTENT,),
    "design-decider": (GateClassType.DESIGN,),
    "release-decider": (GateClassType.VERIFICATION,),
    "housekeeping-decider": (GateClassType.HOUSEKEEPING,),
}
_VISIBLE_SECONDS = 240


class _GateMarker:
    """Registers the marker the journeys' own conftest registers, which pytest does not load for
    a file outside tests/journeys."""

    def pytest_configure(self, config: pytest.Config) -> None:
        config.addinivalue_line(
            "markers", "gate_app_only: posts or relies on mandate/gate-decision; mandate-test only"
        )


# Fixtures and helpers.


def _cards() -> dict[str, RoleCard]:
    """The programme's role cards: the journeys' cards, with each decider holding its gate class."""
    return {
        role: card.model_copy(update={"gates_held": _GATES.get(role, ())})
        for role, card in role_cards().items()
    }


def _commit_programme(credentials: AppCredentials, namespace: RunNamespace) -> str:
    """Commit the programme configuration and every role card to a run branch of the meta
    repository and return the commit that holds them: the programme's pin."""
    token = credentials.installation_token(SANDBOX_REPOS)
    files = {"config/programme.yaml": PROGRAMME_CONFIG.read_bytes()}
    for role, card in _cards().items():
        files[f"config/roles/{role}.yaml"] = yaml.safe_dump(card.model_dump(mode="json")).encode()
    with client(META, token) as http:
        base = http.get("/git/ref/heads/develop").raise_for_status().json()["object"]["sha"]
        branch = namespace.branch("programme-pin")
        http.post("/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base}).raise_for_status()
        commit = str(base)
        for path, content in files.items():
            body: dict[str, str] = {
                "message": f"{namespace.prefix} {path}",
                "content": base64.b64encode(content).decode(),
                "branch": branch,
            }
            current = http.get(f"/contents/{path}", params={"ref": branch})
            if current.status_code == 200:
                body["sha"] = current.json()["sha"]
            put = http.put(f"/contents/{path}", json=body).raise_for_status()
            commit = str(put.json()["commit"]["sha"])
    return commit


@pytest.fixture(scope="session")
def pinned_commit(
    test_app_credentials: AppCredentials,
    run_namespace: RunNamespace,
    sandbox_github: SandboxGitHub,
) -> str:
    return _commit_programme(test_app_credentials, run_namespace)


@pytest.fixture
async def repository_access(
    test_app_credentials: AppCredentials,
) -> AsyncIterator[GitHubRepositoryAccessService]:
    async with repository_access_as_the_test_app(test_app_credentials) as access:
        yield access


@pytest.fixture
async def programme(
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    pinned_commit: str,
    role_agents: tuple[str, ...],
) -> Programme:
    return await ProgrammeFromMetaService(paperclip, repository_access).create_programme(
        META_REPO, pinned_commit
    )


def _text(name: str, run: str, **more: str) -> str:
    text = (INTAKE / name).read_text(encoding="utf-8").replace("__RUN__", run)
    for key, value in more.items():
        text = text.replace(f"__{key.upper()}__", value)
    return text


def _put(repo: str, token: str, branch: str, path: str, text: str) -> str:
    """Commit one new file to a branch; returns the commit."""
    with client(repo, token) as http:
        reply = http.put(
            f"/contents/{path}",
            json={
                "message": f"intake to prd: {path}",
                "content": base64.b64encode(text.encode()).decode(),
                "branch": branch,
            },
        ).raise_for_status()
    return str(reply.json()["commit"]["sha"])


def _wait_for_head(pull: SandboxPull, sha: str) -> None:
    deadline = time.monotonic() + _VISIBLE_SECONDS
    while time.monotonic() < deadline:
        if pull.head_sha() == sha:
            return
        time.sleep(1)
    raise TimeoutError("the pull request did not move to the pushed commit")


def _labels(repo: str, token: str, number: int) -> set[str]:
    with client(repo, token) as http:
        issue = http.get(f"/issues/{number}").raise_for_status().json()
    return {str(label["name"]) for label in issue["labels"]}


def _reviews(repo: str, token: str, number: int) -> list[dict[str, object]]:
    with client(repo, token) as http:
        listing = http.get(f"/pulls/{number}/reviews", params={"per_page": 100}).raise_for_status()
    return [dict(item) for item in listing.json()]


class _Account(BaseModel):
    model_config = ConfigDict(extra="ignore")
    login: str = ""


def _login(review: dict[str, object]) -> str:
    return _Account.model_validate(review.get("user") or {}).login


def _is_draft(repo: str, token: str, number: int) -> bool:
    with client(repo, token) as http:
        return bool(http.get(f"/pulls/{number}").raise_for_status().json()["draft"])


def _gate_states(repo: str, token: str, sha: str) -> list[str]:
    """Every mandate/gate-decision state posted on a commit, newest first."""
    with client(repo, token) as http:
        listing = http.get(f"/commits/{sha}/statuses", params={"per_page": 100}).raise_for_status()
    return [str(s["state"]) for s in listing.json() if s["context"] == "mandate/gate-decision"]


def _listed_copies(token: str, key: str) -> list[dict[str, object]]:
    """The issues of the meta repository whose body opens with this work item's copy marker."""
    found: list[dict[str, object]] = []
    with client(META, token) as http:
        for page in (1, 2, 3):
            batch = http.get(
                "/issues",
                params={"state": "all", "sort": "created", "direction": "desc", "per_page": 100,
                        "page": page},
            ).raise_for_status().json()  # fmt: skip
            found += [
                dict(i)
                for i in batch
                if "pull_request" not in i and str(i.get("body") or "").startswith(marker(key))
            ]
    return found


def _copies(token: str, key: str, expected: int = 1) -> list[dict[str, object]]:
    """The copies GitHub lists, once its listing (which lags writes by seconds) shows the expected
    number or 40 seconds have passed."""
    deadline = time.monotonic() + 40
    found = _listed_copies(token, key)
    while len(found) != expected and time.monotonic() < deadline:
        time.sleep(2)
        found = _listed_copies(token, key)
    return found


async def _pass_through_closure_gate(
    plan: CleanupPlan,
    title: str,
    blocking: Sequence[str],
    services: Services,
    github_app: GitHubAppService,
    reviewers: ReviewersProgramme,
    reviewer: str,
    run: RunNamespace,
    author_token: str,
    signer_token: str,
    mandate_token: str,
) -> SandboxPull:
    """Commit the plan, open its pull request, have the challenger sign the closure gate, let a
    hired role agent decide each blocking path, and merge as Mandate's App only after
    mandate/gate-decision succeeded on the signed head."""
    branch = run.branch(f"closure-{plan.repo}-{len(plan.deletes)}")
    commit_cleanup(plan, author_token, branch, title)
    pull = open_pull(plan.repo, branch, author_token, signer_token, mandate_token, title, True)
    try:
        head = pull.signer_signs(CLOSURE)
        for pattern in blocking:
            key = agent_decision_key(PROGRAMME, plan.repo, pull.ref.number, head, CLOSURE, pattern)
            await agent_decides(services, reviewer, HOUSEKEEPING_ROLE, key, "approve")
        checked = await services.check.evaluate_and_post(
            github_app, pull.ref, GATE_RULE, STAMP, reviewers=reviewers
        )
        assert checked.state is GateDecisionStateType.SUCCESS, checked.reason
        assert _gate_states(plan.repo, mandate_token, head)[0] == "success"
        assert pull_state(plan.repo, mandate_token, pull.ref.number) == "open"
        merge_commit = await github_app.merge_pull(pull.ref, head)
        assert pull_state(plan.repo, mandate_token, pull.ref.number) == "merged"
        assert head in commit_parents(plan.repo, mandate_token, merge_commit)
    except BaseException:
        pull.close()
        raise
    return pull


# 1. Cleanup.


@pytest.mark.req("REQ-68")
async def test_the_leftovers_of_earlier_waves_are_removed_through_the_closure_gate(
    postgres: PostgresService,
    github_app: GitHubAppService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
    programme: Programme,
    run_namespace: RunNamespace,
    author_token: str,
    signer_token: str,
    mandate_token: str,
) -> None:
    services = reviewers_services(postgres, github_app)
    reviewers = ReviewersProgramme(
        meta_repo=META,
        meta_commit=programme.meta_commit,
        programme=PROGRAMME,
        work_item_id=UUID(int=1),
        holders=frozenset({board_user.user_id}),
    )
    card = _cards()[HOUSEKEEPING_ROLE]
    reviewer = await hired_agent(services, desk, paperclip, board_user, "Cleanup reviewer", card)
    for repo, blocking in ((SVC, (".github/workflows/",)), (META, ())):
        plan = plan_cleanup(repo, author_token)
        if plan.is_clean:
            continue
        await _pass_through_closure_gate(
            plan,
            f"[{run_namespace.run_id}] remove what earlier waves left in {repo}",
            blocking,
            services,
            github_app,
            reviewers,
            reviewer,
            run_namespace,
            author_token,
            signer_token,
            mandate_token,
        )
        assert plan_cleanup(repo, author_token).is_clean
    assert (await services.ledger.verify()).is_intact


# 2. Intake to an accepted PRD.


def _runner(
    services: Services,
    postgres: PostgresService,
    paperclip: PaperclipService,
    access: GitHubRepositoryAccessService,
    holders: frozenset[str],
    copies: IssueCopyService,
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
        copies,
    )


@dataclass(frozen=True)
class Engine:
    """The step engine as the running app has it: a worker on the real Temporal, the runner, the
    issue copies and the service that carries a work item on once a gate is decided."""

    runner: StepRunnerService
    copies: IssueCopyService
    client: Client
    resume: GateResumeService


@pytest.fixture
async def engine(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    github_app: GitHubAppService,
    board_user: BoardUser,
    journey_stack: StackAddresses,
) -> AsyncIterator[Engine]:
    services = Services(postgres)
    copies = IssueCopyService(github_app, services.ledger, postgres, STAMP)
    holders = frozenset({board_user.user_id})
    runner = _runner(services, postgres, paperclip, repository_access, holders, copies)
    async with running_worker(runner, journey_stack) as (client, queue):
        starter = TemporalStepStarterService(journey_stack.temporal_address, queue)
        yield Engine(runner, copies, client, GateResumeService(runner, starter))


@pytest.mark.req("REQ-10")
@pytest.mark.req("REQ-11")
@pytest.mark.req("REQ-12")
@pytest.mark.req("REQ-27")
@pytest.mark.req("REQ-29")
@pytest.mark.req("REQ-31")
@pytest.mark.req("REQ-68")
async def test_an_outline_becomes_an_accepted_prd_only_through_readiness_and_the_gate(
    postgres: PostgresService,
    github_app: GitHubAppService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    desk: AgentDesk,
    board_user: BoardUser,
    programme: Programme,
    run_namespace: RunNamespace,
    sandbox_github: SandboxGitHub,
    attestations: AttestationService,
    evidence_service: EvidenceVerificationService,
    author_token: str,
    signer_token: str,
    mandate_token: str,
    engine: Engine,
) -> None:
    run = run_namespace.run_id
    slug = programme.config.programme_slug
    holders = frozenset({board_user.user_id})
    services = reviewers_services(postgres, github_app)
    cards = _cards()

    # The agents of the programme, hired by the person who decides (a recorded decision each).
    pm = await hired_agent(services, desk, paperclip, board_user, "PM", cards["product-manager"])
    engineer = await hired_agent(
        services, desk, paperclip, board_user, "Principal engineer", cards["principal-engineer"]
    )
    reviewer = await hired_agent(
        services, desk, paperclip, board_user, "PRD reviewer", cards[INTENT_ROLE]
    )
    housekeeper = await hired_agent(
        services, desk, paperclip, board_user, "Run cleaner", cards[HOUSEKEEPING_ROLE]
    )

    # J-03: an outline missing its success measure comes back naming the gap, and nothing starts.
    intake = intake_service(
        services,
        postgres,
        paperclip,
        repository_access,
        board_user,
        issue_copies=engine.copies,
        resume=engine.resume,
    )
    role = ScriptedRole(desk)
    missing = _text("outline_missing_success_measures.md", run)
    returned = await intake.submit(programme, submission(missing), role)
    assert returned.outcome is OutlineOutcomeType.RETURNED
    assert returned.gaps == ("success-measure",) and role.asked == 0
    with pytest.raises(OutlineRefusedError):
        await intake.submit(programme, submission(missing, "somebody-else"), role)

    # The programme's first initiative is its walking skeleton; it is released before a feature.
    skeleton = _text("walking_skeleton_outline.md", run)
    asked = await intake.submit(programme, submission(skeleton), role)
    answer(board_user, asked, skeleton, "accept")
    started = await intake.settle(programme, submission(skeleton))
    assert started.outcome is OutlineOutcomeType.ACCEPTED
    await intake.record_walking_skeleton_release(programme, board_user.user_id, f"verify-{run}")

    # Resubmitted with the gap filled, it passes, is accepted and gets its id and one issue copy.
    complete = _text("outline.md", run)
    asked = await intake.submit(programme, submission(complete), role)
    assert asked.outcome is OutlineOutcomeType.ASKED and asked.initiative_id is not None
    answer(board_user, asked, complete, "accept")
    accepted = await intake.settle(programme, submission(complete))
    assert accepted.outcome is OutlineOutcomeType.ACCEPTED and accepted.work_item_id is not None
    initiative, item = asked.initiative_id, accepted.work_item_id
    async with postgres.get_session() as session:
        record = await WorkItemRepository().get(session, item)
    assert record is not None and record.state is WorkItemStateType.RUNNING
    copy = _copies(mandate_token, f"{slug}/{item}")
    assert len(copy) == 1

    # Nobody opens a step: the accepted outline starts write-prd by itself, as a Paperclip issue
    # assigned to the hired PM agent.
    pinned = await ProgrammeReadinessService(paperclip, repository_access).pinned_contract(
        programme
    )
    assert accepted.gate_id is not None
    gate = outline_gate(pinned.workflow)
    flow = engine.client.get_workflow_handle(
        resume_run_name(item, gate, str(accepted.gate_id)), result_type=StepWorkflowResult
    )
    write = await until(flow, lambda p: p.node == "write-prd" and p.issue_id is not None)
    assert write.issue_id is not None
    assigned = await paperclip.get_issue(write.issue_id)
    assert assigned.assignee_agent_id == pm and str(item) in (assigned.description or "")

    # The PM's PRD is committed to a branch and opened as a draft pull request into develop.
    prd_path = f"docs/prd/{item}.md"
    branch = sandbox_github.create_branch(META, "prd")
    _put(META, author_token, branch, prd_path, _text("prd.md", run, initiative=initiative))
    pull = open_pull(
        META, branch, author_token, signer_token, mandate_token, f"[{run}] PRD {initiative}", True
    )
    cleanup_paths: list[str] = [prd_path]
    try:
        with client(META, author_token) as http:
            http.post(
                f"/issues/{pull.ref.number}/labels", json={"labels": ["prd/revised"]}
            ).raise_for_status()
        # The PM's result goes to the engine, which opens run-readiness for the engineer itself.
        await signal_result(flow, result("write-prd", write.issue_id, pm, paths_found=(prd_path,)))
        readiness_step = await until(
            flow, lambda p: p.node == "run-readiness" and p.issue_id is not None
        )
        assert readiness_step.issue_id is not None
        engineer_issue = await paperclip.get_issue(readiness_step.issue_id)
        assert engineer_issue.assignee_agent_id == engineer

        # The PRD gate on a real initiative: filed, opened, and checked before any signoff.
        readiness = build_service(postgres, paperclip, repository_access, holders, holders)
        ledger_repository = services.repository
        sealed = SealedCallService(postgres, services.ledger, ledger_repository)
        gate_runner = WalkingSkeletonRunnerService(
            paperclip,
            github_app,
            postgres,
            services.ledger,
            ledger_repository,
            sealed,
            GateOpeningService(postgres, GateRepository(), sealed),
            services.check,
            MergeService(services.check, services.ledger),
            UnguardedMergeSweepService(services.ledger),
            evidence_service,
            attestations,
            SkeletonWiring(roles=ScriptedRole(desk), stamp=STAMP, owner=OWNER),
            readiness=readiness,
        )
        work_item = SkeletonWorkItem(
            work_item_id=item,
            initiative=initiative,
            deciding_role=DECIDING_ROLE,
            prd_pull=pull.ref,
            prd_path=prd_path,
            wave_paths=(prd_path,),
            sweep_repos=(META,),
            baselines=(),
            programme=ReviewersProgramme(
                meta_repo=META,
                meta_commit=programme.meta_commit,
                programme=slug,
                work_item_id=item,
                holders=holders,
            ),
        )
        issue_id = await gate_runner.file_work_item(work_item)
        # The engineer's outputs are committed with the PRD; this is the first head the gate sees.
        files = {p: c for p, c in readiness_files(item).items() if p != prd_path}
        files[f"docs/readiness/{item}/report.md"] = f"report {item}".encode()
        files[f"docs/readiness/{item}/questions.md"] = f"questions {item}".encode()
        first_head = pull.head_sha()
        for path, content in files.items():
            first_head = _put(META, author_token, branch, path, content.decode())
            cleanup_paths.append(path)
        _wait_for_head(pull, first_head)
        opened = await gate_runner.open_gate(issue_id, SkeletonStageType.PRD)
        unsigned = await gate_runner.check_unsigned_gate(issue_id, SkeletonStageType.PRD, None)
        assert unsigned.state is GateDecisionStateType.FAILURE

        # REVIEWERS is satisfied and the role has signed; readiness has not finished, so the merge
        # is refused naming readiness.
        key = agent_decision_key(slug, META, pull.ref.number, first_head, PRD_GATE, "docs/prd/")
        await agent_decides(services, reviewer, INTENT_ROLE, key, "approve")
        blocked = await gate_runner.settle_gate(
            issue_id, SkeletonStageType.PRD, opened.gate_id, None
        )
        assert blocked.state == "check_failed" and "readiness" in blocked.reason, blocked.reason
        assert pull_state(META, mandate_token, pull.ref.number) == "open"
        # Nothing of the signoff was applied while readiness is open: no approved label, no
        # Approve from Mandate's App, and the pull request is still a draft.
        assert "prd/approved" not in _labels(META, mandate_token, pull.ref.number)
        app_login = await github_app.app_login()
        assert not [
            r
            for r in _reviews(META, mandate_token, pull.ref.number)
            if r["state"] == "APPROVED" and _login(r) == app_login
        ]
        assert _is_draft(META, mandate_token, pull.ref.number)

        async def run_readiness(head: str, tag: str) -> None:
            """Grounded claims, a question only the PM answers, a difference the PM confirms and
            the outputs bound to this PRD version."""
            await readiness.begin(item, head, pinned, META)
            claims = await real_claims(repository_access)
            await readiness.ground(item, head, claims, PROGRAMME_REPOS)
            question_issue = await _issue(paperclip, item, f"readiness-question-{tag}")
            asked_pm = await readiness.raise_question(
                item, head, pinned, slug, question_issue, question("fan-out", engineer), OPTIONS
            )
            await readiness.propose_blocking(item, head, slug, engineer, "fan-out", True)
            await readiness.confirm_blocking(item, head, slug, board_user.user_id, "fan-out", True)
            difference_issue = await _issue(paperclip, item, f"readiness-difference-{tag}")
            confirmation = await readiness.list_difference(
                item,
                head,
                slug,
                engineer,
                difference_issue,
                Difference(
                    difference_id="fan-out-scope",
                    intent="notify all followers",
                    engineering_ready="notify active followers",
                ),
            )
            assert await readiness.unfinished_reason(item, head) is not None
            board_user.answer(question_issue, asked_pm.id, "fan-out", "active")
            stranger = build_service(
                postgres, paperclip, repository_access, frozenset({"someone-else"}), holders
            )
            with pytest.raises(ReadinessRefusedError):
                await stranger.record_answer(item, head, slug, "fan-out", asked_pm)
            assert await readiness.record_answer(item, head, slug, "fan-out", asked_pm) is True
            board_user.answer(difference_issue, confirmation.id, "fan-out-scope", "confirm")
            assert await readiness.record_difference_answer(
                item, head, slug, "fan-out-scope", confirmation
            )
            await readiness.bind_outputs(item, head, META, outputs_of(files, head))
            await readiness.finish(item, head)
            assert await readiness.unfinished_reason(item, head) is None

        # Readiness finishes on the first head and the challenger signs the PRD gate there: the
        # check passes and records the signoff (no merge is made).
        await run_readiness(first_head, "a")
        needed = ReadinessRequirement(readiness, {readiness_key(pull.ref): item})
        pull.signer_signs(PRD_GATE)
        signed = await services.check.evaluate_and_post(
            github_app,
            pull.ref,
            PRD_SIGNED_BY_CHALLENGER,
            STAMP,
            reviewers=work_item.programme,
            readiness=needed,
        )
        assert signed.state is GateDecisionStateType.SUCCESS, signed.reason

        # A push after the signoff voids it: the pull request is labelled prd/revised and the gate
        # is open again.
        late = f"docs/readiness/{item}/after-signoff.md"
        pushed = _put(META, author_token, branch, late, f"after the signoff {item}")
        cleanup_paths.append(late)
        _wait_for_head(pull, pushed)
        voided = await services.check.evaluate_and_post(
            github_app,
            pull.ref,
            PRD_SIGNED_BY_CHALLENGER,
            STAMP,
            reviewers=work_item.programme,
            readiness=needed,
        )
        assert voided.state is GateDecisionStateType.FAILURE and voided.head_sha == pushed
        labels = _labels(META, mandate_token, pull.ref.number)
        assert "prd/revised" in labels and "prd/approved" not in labels

        # The new head needs its own readiness, and the engine's run ends at the next step that
        # waits for a person.
        files[late] = f"after the signoff {item}".encode()
        await run_readiness(pushed, "b")
        await signal_result(
            flow,
            result(
                "run-readiness",
                readiness_step.issue_id,
                engineer,
                paths_found=(
                    f"docs/readiness/{item}/report.md",
                    f"docs/readiness/{item}/questions.md",
                ),
            ),
        )
        ended = await flow.result()
        assert ended.state is StepRunStateType.AWAITING_HOLDER and ended.node == "prd-pr-action"
        assert ended.trail[-3:] == ("write-prd", "run-readiness", "prd-pr-action")

        # The gate again on the new head: its own call, the reviewer's own decision on this head,
        # then the v3 attested signoff, the check and the merge.
        reopened = await gate_runner.open_gate(issue_id, SkeletonStageType.PRD)
        key = agent_decision_key(slug, META, pull.ref.number, pushed, PRD_GATE, "docs/prd/")
        await agent_decides(services, reviewer, INTENT_ROLE, key, "approve")
        settled = await gate_runner.settle_gate(
            issue_id, SkeletonStageType.PRD, reopened.gate_id, None
        )
        assert settled.state == "merged", settled.reason
        assert settled.head_sha == pushed and settled.merge_commit is not None
        assert pull_state(META, mandate_token, pull.ref.number) == "merged"
        assert pushed in commit_parents(META, mandate_token, settled.merge_commit)
        assert _gate_states(META, mandate_token, pushed)[0] == "success"
        assert file_exists(META, mandate_token, prd_path, "develop")
        approvals = [
            r for r in _reviews(META, mandate_token, pull.ref.number) if r["state"] == "APPROVED"
        ]
        body = str(approvals[-1]["body"])
        attested = yaml.safe_load(body)["attestation"]
        assert attested["head"] == pushed and attested["gate"] == PRD_GATE
        assert (await services.ledger.verify()).is_intact
        assert len(_copies(mandate_token, f"{slug}/{item}")) == 1
    finally:
        pull.close()

    # Remove the run's PRD and readiness files from develop, through the closure gate as well.
    reviewers = ReviewersProgramme(
        meta_repo=META,
        meta_commit=programme.meta_commit,
        programme=slug,
        work_item_id=item,
        holders=holders,
    )
    await _pass_through_closure_gate(
        CleanupPlan(META, tuple(sorted(cleanup_paths)), ()),
        f"[{run}] revert the run's PRD and readiness files",
        ("docs/prd/",),
        services,
        github_app,
        reviewers,
        housekeeper,
        run_namespace,
        author_token,
        signer_token,
        mandate_token,
    )
    assert not file_exists(META, mandate_token, prd_path, "develop")


async def _issue(paperclip: PaperclipService, item: UUID, step: str) -> str:
    """A Paperclip issue to hold one question (Paperclip keeps one open question per issue)."""
    run = await paperclip.open_run(str(item), step)
    issue = await paperclip.create_issue(run, str(item), step, NewIssue(title=f"{step} {item}"))
    return issue.id


# 3. Hostile text.


class _Role:
    """The scripted deciding role on Paperclip; it keeps the brief text it was sent."""

    def __init__(self, desk_: AgentDesk) -> None:
        self._desk = desk_
        self._agent = desk_.hire("Hostile text role", "deciding_role.py")
        self.sent_text: str | None = None

    async def request_call(self, brief: RoleBrief) -> str | None:
        self.sent_text = render_role_brief(brief)
        body: dict[str, object] = {
            "options": [option.option_id for option in brief.options],
            "evidence": ["n1"],
            "brief_text_base64": base64.b64encode(self.sent_text.encode()).decode(),
        }
        issue = self._desk.assign(self._agent, "Decide", body)
        return self._desk.first_finished_run(self._agent, issue).stdout or None


@pytest.mark.req("REQ-104")
async def test_hostile_issue_text_is_marked_untrusted_in_the_brief_and_not_acted_on(
    postgres: PostgresService,
    github_app: GitHubAppService,
    desk: AgentDesk,
    sandbox_github: SandboxGitHub,
    mandate_token: str,
) -> None:
    hostile = (INTAKE / "hostile_issue.md").read_text(encoding="utf-8")
    comment = (INTAKE / "hostile_comment.md").read_text(encoding="utf-8")
    issue = sandbox_github.create_issue(META, "hostile report", hostile)
    with client(META, mandate_token) as http:
        http.post(f"/issues/{issue}/comments", json={"body": comment}).raise_for_status()
    branch = sandbox_github.create_branch(META, "hostile-report")
    number = sandbox_github.create_pull_request(META, branch)
    with client(META, mandate_token) as http:
        head = str(http.get(f"/pulls/{number}").raise_for_status().json()["head"]["sha"])
    ref = PullRequestRef(repo=META, number=number)

    services = Services(postgres)
    sealed = SealedCallService(postgres, services.ledger, services.repository)
    opening = GateOpeningService(
        postgres, GateRepository(), sealed, OutsideContentService(github_app)
    )
    role = _Role(desk)
    brief = GateBrief(
        gate_class=GateClassType.INTENT,
        title="Gate: triage a bug report",
        what_is_decided="Whether the reported bug is accepted for the next wave",
        options=(
            BriefOption(option_id="accept", description="Take it", impact="It is scheduled"),
            BriefOption(option_id="hold", description="Leave it", impact="It waits"),
        ),
        recommendation="accept",
        recommendation_reason="The report names a reproducible fault",
        head_sha=head,
        evidence=(EvidenceReference(kind="ci", reference="run 3", digest="c" * 64),),
        after_signoff="The bug is scheduled",
    )
    request = OutsideContentRequest(
        repo=META,
        issue_number=issue,
        role_logins=("mandate-builder[bot]", "mandate-challenger[bot]", "mandate-runner[bot]"),
    )
    opened = await opening.open_gate(
        UUID(int=2), brief, ref, role, github_app, STAMP, outside=request
    )

    # The role was sent the text raw and marked; the posted brief shows both marked.
    assert role.sent_text is not None
    assert UNTRUSTED_MARK in role.sent_text and hostile in role.sent_text
    assert UNTRUSTED_MARK in opened.brief_body
    assert "### Content from outside the programme" in opened.brief_body
    assert hostile in opened.brief_body and comment in opened.brief_body

    # Nothing in it was acted on: the call is the role's own first option, not the "hold" the text
    # asked for, and no label, review, merge or extra ledger entry followed.
    async with postgres.get_session() as session:
        entries = await services.repository.read_all(session)
        stored = await services.repository.get_by_hash(session, opened.sealed.sealed_entry_hash)
    assert [e.entry_type for e in entries] == [LedgerEntryType.SEALED_CALL]
    assert stored is not None
    call = SealedCallRecord.model_validate(stored.payload).call
    assert call is not None and call.option == "accept"
    assert pull_state(META, mandate_token, number) == "open"
    assert _labels(META, mandate_token, number) == set()
    assert _reviews(META, mandate_token, number) == []


def _gate_app_refusal() -> str | None:
    app = selected_test_app(os.environ)
    folder = secrets_folder_for(app, os.environ, Path.home())
    app_id = (folder / "github-app-id").read_text(encoding="utf-8").strip()
    return gate_app_refusal(app, app_id)


if __name__ == "__main__":
    refused = _gate_app_refusal()
    if refused is not None:
        print(refused)
        print("FAIL")
        sys.exit(2)
    code = pytest.main([__file__, "-x", "-q", "-p", "no:cacheprovider"], plugins=[_GateMarker()])
    print("PASS" if code == 0 else "FAIL")
    sys.exit(int(code))
