"""Shared pieces of the REVIEWERS journeys: the services wired with REVIEWERS, a pinned meta
commit that holds the role cards, hired agents, and the agents' recorded decisions."""

import base64
import uuid
from datetime import UTC, datetime

import httpx
import yaml

from src.business_services.gates.reviewers_scope_service import ReviewersScopeService
from src.business_services.gates.reviewers_service import ReviewersService
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.gates.reviewers_rules import agent_decision_key, agent_hold_key
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import GateClassType, PullRequestRef
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference, RungType
from src.models.reviewers_models import ReviewersProgramme
from src.models.role_models import RoleCard
from src.models.signoff_models import MANDATE_ACTOR
from tests.journeys.hire_a_role.support import candidate_agent, card_for, contract_roles, hire
from tests.journeys.hire_a_role.support import proposal_for, role_service
from tests.journeys.sign_a_gate.conftest import BoardUser, OWNER, REPO
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk

PROGRAMME = "mandate-sandbox"
GATE_ROLE = "housekeeping-decider"
OTHER_ROLE = "design-decider"
PATTERN = "docs/spec/"
"""A blocking path of the sandbox REVIEWERS that a team owns. docs/prd/ and docs/outline/ are
owned by Mandate's merge App since sandbox 274538a (5 Dec 2026), so the team rules are proved on
docs/spec/."""
_GATE_ID = "closure"


def reviewers_services(postgres: PostgresService, github: GitHubAppService) -> Services:
    """The gate services with REVIEWERS wired the way the container wires it."""
    base = Services(postgres)
    scopes = ReviewersScopeService(
        GitHubRepositoryAccessService(github),
        base.repository,
        WorkItemRepository(),
        postgres,
        base.ledger,
    )
    reviewers = ReviewersService(base.ledger, role_service(base), scopes)
    return Services(postgres, reviewers)


def pinned_meta_commit(token: str, branch: str, cards: list[RoleCard]) -> str:
    """Commit the role cards to config/roles/{role}.yaml on a branch of the sandbox meta
    repository moved to develop's tip first (the repository's default branch is not develop), and return the commit: the programme's pin.
    """
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    base = f"https://api.github.com/repos/{OWNER}/{REPO}"
    develop = httpx.get(f"{base}/git/ref/heads/develop", headers=headers, timeout=30)
    develop.raise_for_status()
    httpx.patch(
        f"{base}/git/refs/heads/{branch}",
        headers=headers,
        json={"sha": develop.json()["object"]["sha"], "force": True},
        timeout=30,
    ).raise_for_status()
    commit = ""
    for card in cards:
        body = yaml.safe_dump(card.model_dump(mode="json"))
        reply = httpx.put(
            f"{base}/contents/config/roles/{card.role}.yaml",
            headers=headers,
            json={
                "message": f"journey card {card.role}",
                "content": base64.b64encode(body.encode()).decode(),
                "branch": branch,
            },
            timeout=30,
        )
        reply.raise_for_status()
        commit = reply.json()["commit"]["sha"]
    return commit


def programme_at(commit: str, board_user: BoardUser) -> ReviewersProgramme:
    return ReviewersProgramme(
        meta_repo=REPO,
        meta_commit=commit,
        programme=PROGRAMME,
        work_item_id=uuid.uuid4(),
        holders=frozenset({board_user.user_id}),
    )


def gate_card(role: str, gates: tuple[GateClassType, ...]) -> RoleCard:
    return card_for(role, gates=gates)


async def hired_agent(
    services: Services,
    desk: AgentDesk,
    paperclip: PaperclipService,
    board_user: BoardUser,
    name: str,
    card: RoleCard,
) -> str:
    """A real Paperclip agent hired into the card's role on the sandbox programme, decided by
    the board user as a person."""
    agent = candidate_agent(desk, name)
    await hire(
        role_service(services),
        proposal_for(agent, card, PROGRAMME),
        contract_roles(),
        desk,
        paperclip,
        board_user,
        "hire",
    )
    return agent


def approve_key(ref: PullRequestRef, head: str) -> str:
    return agent_decision_key(PROGRAMME, ref.repo, ref.number, head, _GATE_ID, PATTERN)


def hold_key(ref: PullRequestRef) -> str:
    return agent_hold_key(PROGRAMME, ref.repo, ref.number, _GATE_ID, PATTERN)


async def agent_decides(services: Services, agent: str, role: str, key: str, choice: str) -> None:
    """The hired agent's own word, recorded in the ledger under its own name at L2."""
    await services.ledger.record_decision_once(
        DecisionRecord(
            actor=agent,
            role=role,
            rung=RungType.L2,
            options_offered=(DecisionOption(option_id=choice, description=choice),),
            choice=choice,
            reasons=("journey decision",),
            evidence=(),
            target_version=key,
            workflow_version="journey",
            model_version="journey",
            decided_at=datetime.now(UTC),
        ),
        STAMP,
        "the agent decided again",
    )


async def produced_by(services: Services, programme: ReviewersProgramme, agent: str) -> None:
    """Mandate's own record that a step of the work item was assigned to this agent."""
    await services.ledger.record_decision_once(
        DecisionRecord(
            actor=MANDATE_ACTOR,
            role="step-assignment",
            rung=RungType.L0,
            options_offered=(DecisionOption(option_id=f"assign:{agent}", description="assign"),),
            choice=f"assign:{agent}",
            reasons=("journey step assignment",),
            evidence=(EvidenceReference(kind="assigned-agent", reference=agent, digest="a" * 64),),
            target_version=f"{programme.work_item_id}:prd-step",
            workflow_version="journey",
            model_version="typed-rule",
            decided_at=datetime.now(UTC),
        ),
        STAMP,
        "reassigned",
    )
