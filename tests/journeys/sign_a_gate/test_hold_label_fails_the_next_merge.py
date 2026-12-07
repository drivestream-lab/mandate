"""Journey: a recorded blocking no applies hold and fails the next merge until it is withdrawn.

Real sandbox pull request under a blocking REVIEWERS path, signed by the gate holder and checked
by Mandate's own App. The reviewer is a hired role agent of the owning team; its recorded no
stands across heads, and removing the hold label by hand changes nothing.
"""

import pytest

from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import GateClassType
from src.models.signoff_models import GateDecisionStateType
from tests.journeys.journey_support import SandboxGitHub
from tests.journeys.sign_a_gate.conftest import GATE_RULE, BoardUser, SandboxDesk
from tests.journeys.sign_a_gate.reviewers_support import (
    PATTERN,
    GATE_ROLE,
    agent_decides,
    approve_key,
    gate_card,
    hired_agent,
    hold_key,
    pinned_meta_commit,
    programme_at,
    reviewers_services,
)
from tests.journeys.sign_a_gate.support import STAMP
from tests.journeys.test_agents.conftest import AgentDesk
from tests.journeys.work_changes_after_approval.support import remove_label

pytestmark = pytest.mark.gate_app_only
HOLD = "hold"


@pytest.mark.req("REQ-121")
async def test_a_recorded_no_holds_the_merge_across_heads_until_the_reviewer_withdraws_it(
    postgres: PostgresService,
    github_app: GitHubAppService,
    sandbox_desk: SandboxDesk,
    sandbox_github: SandboxGitHub,
    mandate_token: str,
    author_token: str,
    signer_token: str,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = reviewers_services(postgres, github_app)
    card = gate_card(GATE_ROLE, (GateClassType.HOUSEKEEPING,))
    branch = sandbox_github.create_branch("mandate-sandbox-meta", "hold-cards")
    programme = programme_at(pinned_meta_commit(mandate_token, branch, [card]), board_user)
    reviewer = await hired_agent(services, desk, paperclip, board_user, "Reviewer", card)

    pull = sandbox_desk.open_pull_request("reviewers-hold")
    pull.author_pushes(f"{PATTERN}reviewers-hold")
    pull.signer_signs()

    async def check() -> tuple[GateDecisionStateType, str]:
        outcome = await services.check.evaluate_and_post(
            github_app, pull.ref, GATE_RULE, STAMP, reviewers=programme
        )
        return outcome.state, outcome.reason

    async def labels() -> tuple[str, ...]:
        return (await github_app.read_pull_request(pull.ref)).labels

    # Approved by its reviewer on this head, the merge passes and carries no hold.
    await agent_decides(
        services, reviewer, GATE_ROLE, approve_key(pull.ref, pull.head_sha()), "approve"
    )
    state, reason = await check()
    assert state is GateDecisionStateType.SUCCESS, reason
    assert HOLD not in await labels()

    # The reviewer records a no: Mandate applies hold and the check fails.
    await agent_decides(services, reviewer, GATE_ROLE, hold_key(pull.ref), "no")
    state, reason = await check()
    assert state is GateDecisionStateType.FAILURE and "recorded no" in reason, reason
    assert HOLD in await labels()

    # Taking the label off by hand changes nothing: the ledger decides, and hold comes back.
    remove_label(author_token, pull.ref, HOLD)
    assert (await check())[0] is GateDecisionStateType.FAILURE
    assert HOLD in await labels()

    # A new head, signed again and approved again, is still held: a no stands across heads.
    pull.author_pushes(f"{PATTERN}reviewers-hold-again")
    pull.review(signer_token, "APPROVE", pull.attestation())
    await agent_decides(
        services, reviewer, GATE_ROLE, approve_key(pull.ref, pull.head_sha()), "approve"
    )
    state, reason = await check()
    assert state is GateDecisionStateType.FAILURE and "recorded no" in reason, reason

    # Only the reviewer's own withdrawal clears it; Mandate then removes hold itself.
    await agent_decides(services, reviewer, GATE_ROLE, hold_key(pull.ref), "withdrawn")
    state, reason = await check()
    assert state is GateDecisionStateType.SUCCESS, reason
    assert HOLD not in await labels()
    assert (await services.ledger.verify()).is_intact
