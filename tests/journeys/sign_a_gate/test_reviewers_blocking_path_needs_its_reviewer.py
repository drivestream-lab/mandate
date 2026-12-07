"""Journey: a change under a blocking REVIEWERS path passes mandate/gate-decision only when that
path's reviewer decided on the head.

Real sandbox pull request (docs/spec/ is blocking and team-owned in the sandbox REVIEWERS, read from develop),
signed by the gate holder, checked by Mandate's own App. The reviewer here is a hired role agent
bound to the platform-engineer team by the sandbox harness config, read at a pinned meta commit
that carries the role cards. No person account takes part: an approval from an account that is
not a team member counts for nothing, and the agent that produced the change cannot decide it.
"""

import pytest

from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import GateClassType
from src.models.signoff_models import GateDecisionStateType
from tests.journeys.sign_a_gate.conftest import (
    GATE_RULE,
    BoardUser,
    SandboxDesk,
)
from tests.journeys.sign_a_gate.reviewers_support import (
    GATE_ROLE,
    OTHER_ROLE,
    PATTERN,
    approve_key,
    agent_decides,
    gate_card,
    hired_agent,
    pinned_meta_commit,
    produced_by,
    programme_at,
    reviewers_services,
)
from tests.journeys.sign_a_gate.support import STAMP
from tests.journeys.test_agents.conftest import AgentDesk
from tests.journeys.journey_support import SandboxGitHub

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-121")
async def test_an_approval_from_an_account_that_is_not_a_team_member_counts_for_nothing(
    postgres: PostgresService, github_app: GitHubAppService, sandbox_desk: SandboxDesk
) -> None:
    services = reviewers_services(postgres, github_app)
    pull = sandbox_desk.open_pull_request("reviewers-stranger")
    pull.author_pushes(f"{PATTERN}reviewers-stranger")
    pull.signer_signs()
    pull.mandate_approves()

    outcome = await services.check.evaluate_and_post(github_app, pull.ref, GATE_RULE, STAMP)

    # The holder signed and Mandate's App approved, yet neither is a member of the owning team.
    assert outcome.state is GateDecisionStateType.FAILURE
    assert "REVIEWERS" in outcome.reason and PATTERN in outcome.reason, outcome.reason
    posted = pull.gate_decision()
    assert posted is not None and posted.state == "failure"


@pytest.mark.req("REQ-121")
@pytest.mark.req("REQ-09")
async def test_a_change_under_a_blocking_path_needs_a_hired_agent_of_its_team_on_the_head(
    postgres: PostgresService,
    github_app: GitHubAppService,
    sandbox_desk: SandboxDesk,
    sandbox_github: SandboxGitHub,
    mandate_token: str,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = reviewers_services(postgres, github_app)
    gate_card_ = gate_card(GATE_ROLE, (GateClassType.HOUSEKEEPING,))
    other_card = gate_card(OTHER_ROLE, (GateClassType.DESIGN,))
    branch = sandbox_github.create_branch("mandate-sandbox-meta", "reviewers-cards")
    programme = programme_at(
        pinned_meta_commit(mandate_token, branch, [gate_card_, other_card]), board_user
    )
    reviewer = await hired_agent(services, desk, paperclip, board_user, "Reviewer", gate_card_)
    author = await hired_agent(services, desk, paperclip, board_user, "Author agent", gate_card_)
    elsewhere = await hired_agent(services, desk, paperclip, board_user, "Other role", other_card)
    await produced_by(services, programme, author)

    pull = sandbox_desk.open_pull_request("reviewers-agent")
    pull.author_pushes(f"{PATTERN}reviewers-agent")
    pull.signer_signs()
    head = pull.head_sha()
    key = approve_key(pull.ref, head)

    async def check() -> tuple[GateDecisionStateType, str]:
        outcome = await services.check.evaluate_and_post(
            github_app, pull.ref, GATE_RULE, STAMP, reviewers=programme
        )
        return outcome.state, outcome.reason

    # Nobody has decided: the signed gate still fails on REVIEWERS.
    state, reason = await check()
    assert state is GateDecisionStateType.FAILURE and PATTERN in reason, reason

    # An agent hired into another role, whose card does not hold this gate, cannot decide it.
    await agent_decides(services, elsewhere, OTHER_ROLE, key, "approve")
    assert (await check())[0] is GateDecisionStateType.FAILURE

    # The agent that produced the change cannot decide it, even hired into the right role.
    await agent_decides(services, author, GATE_ROLE, key, "approve")
    state, reason = await check()
    assert state is GateDecisionStateType.FAILURE, reason

    # The right agent deciding another head does not count either.
    await agent_decides(services, reviewer, GATE_ROLE, approve_key(pull.ref, "f" * 40), "approve")
    assert (await check())[0] is GateDecisionStateType.FAILURE

    # Its own approve on this head, in its role, passes; the check never wrote that entry.
    before = await services.decisions_by(reviewer)
    await agent_decides(services, reviewer, GATE_ROLE, key, "approve")
    state, reason = await check()
    assert state is GateDecisionStateType.SUCCESS, reason
    assert await services.decisions_by(reviewer) == before + 1
    assert pull.gate_decision("success") is not None
    assert (await services.ledger.verify()).is_intact
