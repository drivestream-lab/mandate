"""Shared pieces of the assignment watch and issue copy journeys: role cards in the meta repo,
hiring, and a step assigned the way the lane will assign one."""

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import yaml

from src.business_services.roles.role_service import HIRE_OPTION
from src.business_services.runner.assignment_watch_service import AssignmentWatchService
from src.infra_services.paperclip_service import PaperclipService
from src.models.assignment_watch_models import (
    ASSIGN_OPTION,
    ASSIGNMENT_ROLE,
    ISSUE_EVIDENCE,
    AssignmentWatchWiring,
    StallPolicy,
)
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference, RungType
from src.models.paperclip_models import NewIssue
from src.models.programme_models import Programme
from src.models.role_models import RoleCard
from src.models.signoff_models import MANDATE_ACTOR
from tests.journeys.hire_a_role.support import (
    candidate_agent,
    card_for,
    contract_roles,
    hire,
    proposal_for,
    role_service,
)
from tests.journeys.journey_support import AppCredentials, RunNamespace
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk

OWNER = "drivestream-lab"
META_REPO = "mandate-sandbox-meta"
SKILLS_BY_ROLE: dict[str, tuple[str, ...]] = {
    "product-manager": ("write-outline", "write-prd"),
    "principal-engineer": ("run-readiness",),
    "tech-lead": ("write-spec", "review-spec"),
    "software-engineer": ("build-wave", "close-wave"),
    "code-reviewer": ("review-code",),
    "quality-engineer": ("write-tests",),
    "platform-engineer": ("provision-environment",),
    "intent-decider": ("sign-gate",),
    "design-decider": ("sign-gate",),
    "release-decider": ("sign-gate",),
    "housekeeping-decider": ("sign-gate",),
}
"""The role cards the programme keeps: which skills each contract role holds."""


def role_cards() -> dict[str, RoleCard]:
    return {
        role: card_for(role).model_copy(update={"skills": skills})
        for role, skills in SKILLS_BY_ROLE.items()
    }


def commit_role_cards(
    credentials: AppCredentials, namespace: RunNamespace, programme_config: bytes
) -> str:
    """Commit the programme configuration and every role card to a run branch of the meta repo,
    and return the commit that holds them all."""
    token = credentials.installation_token(("mandate-sandbox-svc", META_REPO))
    own = programme_config.replace(
        b"programme_slug: mandate-sandbox", b"programme_slug: kept-services"
    )
    assert own != programme_config
    files = {"config/programme.yaml": own}
    for role, card in role_cards().items():
        files[f"config/roles/{role}.yaml"] = yaml.safe_dump(card.model_dump(mode="json")).encode()
    with httpx.Client(
        base_url=f"https://api.github.com/repos/{OWNER}/{META_REPO}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    ) as client:
        base = client.get("/git/ref/heads/develop").raise_for_status().json()["object"]["sha"]
        branch = namespace.branch("role-cards")
        client.post(
            "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base}
        ).raise_for_status()
        commit = base
        for path, content in files.items():
            body: dict[str, str] = {
                "message": f"{namespace.prefix} {path}",
                "content": base64.b64encode(content).decode(),
                "branch": branch,
            }
            current = client.get(f"/contents/{path}", params={"ref": branch})
            if current.status_code == 200:
                body["sha"] = current.json()["sha"]
            commit = str(
                client.put(f"/contents/{path}", json=body)
                .raise_for_status()
                .json()["commit"]["sha"]
            )
        return commit


async def hire_into(
    services: Services,
    programme: Programme,
    role: str,
    desk: AgentDesk,
    paperclip: PaperclipService,
    board_user: BoardUser,
    candidate: str = "",
) -> str:
    """Hire a real Paperclip agent into the role on the programme, decided by the board user."""
    agent = candidate_agent(desk, f"Step {role}{candidate}")
    chosen = await decide_hire(
        services, programme, role, agent, desk, paperclip, board_user, HIRE_OPTION
    )
    assert chosen == HIRE_OPTION
    return agent


async def decide_hire(
    services: Services,
    programme: Programme,
    role: str,
    agent: str,
    desk: AgentDesk,
    paperclip: PaperclipService,
    board_user: BoardUser,
    answer: str,
) -> str | None:
    """Put the agent to the board user for the role and record the answer (hire or decline)."""
    proposal = proposal_for(agent, role_cards()[role], programme=programme.config.programme_slug)
    return await hire(
        role_service(services),
        proposal,
        contract_roles(),
        desk,
        paperclip,
        board_user,
        answer,
    )


def assignment_watch(
    services: Services, paperclip: PaperclipService, holders: frozenset[str], stall_after: timedelta
) -> AssignmentWatchService:
    return AssignmentWatchService(
        paperclip,
        services.ledger,
        role_service(services),
        AssignmentWatchWiring(stamp=STAMP, holders=holders),
        StallPolicy(after=stall_after),
    )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def assign_step(
    services: Services,
    paperclip: PaperclipService,
    item: UUID,
    node: str,
    visit: int,
    role: str,
    agent_id: str,
) -> str:
    """Assign one step the way the ledger and Paperclip expect: file the issue unassigned, record
    the assignment with the issue it is made on, then tell Paperclip. Returns the issue id."""
    step = f"{node}:{visit}"
    card = role_cards()[role]
    run = await paperclip.open_run(str(item), step)
    issue = await paperclip.create_issue(
        run,
        str(item),
        step,
        NewIssue(
            title=f"{node} visit {visit} for work item {item}"[:240],
            description=f"Work item: {item}\nStep: {node} visit {visit} (role {role})",
        ),
    )
    chosen = f"{ASSIGN_OPTION}:{agent_id}"
    await services.ledger.record_decision_once(
        DecisionRecord(
            actor=MANDATE_ACTOR,
            role=ASSIGNMENT_ROLE,
            rung=RungType.L0,
            options_offered=(
                DecisionOption(option_id="refuse", description="A step decision"),
                DecisionOption(option_id=chosen, description="A step decision"),
            ),
            choice=chosen,
            reasons=(f"{node} goes to {agent_id} hired as {card.role}",),
            evidence=(
                EvidenceReference(
                    kind="role-card", reference=f"{card.role}@v{card.version}", digest=card.digest()
                ),
                EvidenceReference(
                    kind="assigned-agent", reference=agent_id, digest=_sha256(agent_id)
                ),
                EvidenceReference(
                    kind=ISSUE_EVIDENCE, reference=issue.id, digest=_sha256(issue.id)
                ),
            ),
            target_version=f"{item}:{step}",
            workflow_version="assignment-watch-journey/1",
            model_version="typed-rule",
            decided_at=datetime.now(UTC),
        ),
        STAMP,
        "the decision changed",
    )
    await paperclip.assign_issue(run, str(item), f"{step}@{agent_id}", issue.id, agent_id)
    return issue.id
