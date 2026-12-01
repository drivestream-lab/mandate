"""Journey: the PRD gate refuses a real signed PRD pull request until its work item's readiness has
finished for that head, through the gate check itself (event check and re-check).

The check posts mandate/gate-decision, so this runs only as mandate-test. The PRD is a sandbox pull
request whose head carries the five readiness outputs as real files.
"""

from uuid import uuid4

import pytest

from src.business_services.gates.gate_decision_check_service import ReadinessRequirement
from src.engine.gates.digest_rules import file_digest
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.ledger_models import RungType
from src.models.readiness_models import OutputType, ReadinessOutput
from src.models.signoff_models import GateDecisionStateType, GateIdType, GateRule
from tests.journeys.make_a_prd_engineering_ready.support import (
    OPTIONS,
    PROGRAMME_REPOS,
    new_stage,
    question,
    real_claims,
)
from tests.journeys.sign_a_gate.conftest import REPO, SIGNER_LOGIN, BoardUser, SandboxDesk
from tests.journeys.sign_a_gate.support import STAMP
from tests.journeys.test_agents.conftest import AgentDesk
from tests.journeys.v3_signoff import ARTIFACT_PATH

pytestmark = pytest.mark.gate_app_only

PRD_RULE = GateRule(
    gate=GateIdType.PRD,
    branch="develop",
    rung=RungType.L2,
    holders=frozenset({SIGNER_LOGIN}),
    artifact_paths=(ARTIFACT_PATH,),
)


@pytest.mark.req("REQ-27")
async def test_the_prd_gate_refuses_a_signed_pull_request_until_readiness_finished(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
    repository_access: GitHubRepositoryAccessService,
    github_app: GitHubAppService,
    sandbox_desk: SandboxDesk,
) -> None:
    pull = sandbox_desk.open_pull_request("prd-readiness")
    outputs: list[tuple[OutputType, str]] = []
    for kind in OutputType:
        name = f"readiness-{kind.value}-{uuid4().hex[:6]}"
        pull.author_pushes(name)
        outputs.append((kind, name))
    pull.signer_signs(GateIdType.PRD.value)
    head = pull.head_sha()

    stage = await new_stage(
        postgres, paperclip, desk, board_user, repository_access, REPO, ARTIFACT_PATH, uuid4()
    )
    bound = tuple(
        ReadinessOutput(
            type=kind,
            path=f"{name}.txt",
            digest=file_digest(name.encode()),
            prd_version=head,
        )
        for kind, name in outputs
    )
    stage = stage.at(head, bound)
    service, item = stage.service, stage.work_item_id
    check = stage.services.check
    needed = ReadinessRequirement(service, {f"{REPO}#{pull.ref.number}": item})
    await service.begin(item, head, stage.pinned, REPO)
    await service.ground(item, head, await real_claims(repository_access), PROGRAMME_REPOS)
    asked = await service.raise_question(
        item,
        head,
        stage.pinned,
        "alpha",
        stage.issue_id,
        question("fan-out", stage.engineer),
        OPTIONS,
    )
    await service.bind_outputs(item, head, REPO, bound)

    # Signed and otherwise fine, but readiness is not wired, then not finished: failure each time.
    unwired = await check.evaluate_and_post(github_app, pull.ref, PRD_RULE, STAMP)
    assert unwired.state is GateDecisionStateType.FAILURE
    assert "readiness not wired" in unwired.reason
    open_question = await check.evaluate_and_post(
        github_app, pull.ref, PRD_RULE, STAMP, readiness=needed
    )
    assert open_question.state is GateDecisionStateType.FAILURE
    assert "readiness has not finished" in open_question.reason
    posted = pull.gate_decision("failure")
    assert posted is not None and posted.state == "failure"

    # The PM answers and the stage finishes: the same signed head now passes.
    board_user.answer(stage.issue_id, asked.id, "fan-out", "active")
    assert await service.record_answer(item, head, "alpha", "fan-out", asked)
    await service.finish(item, head)
    passed = await check.evaluate_and_post(github_app, pull.ref, PRD_RULE, STAMP, readiness=needed)
    assert passed.state is GateDecisionStateType.SUCCESS

    # The re-check downgrades the standing success when readiness is no longer wired for it.
    report = await check.recheck_open_gates(github_app, (REPO,), (PRD_RULE,), STAMP)
    assert [o for o in report.outcomes if o.head_sha == head][0].state is (
        GateDecisionStateType.FAILURE
    )
    again = await check.recheck_open_gates(
        github_app, (REPO,), (PRD_RULE,), STAMP, readiness=needed
    )
    assert [o for o in again.outcomes if o.head_sha == head][0].state is (
        GateDecisionStateType.SUCCESS
    )
