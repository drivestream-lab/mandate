"""Journey: the stage cannot finish while a blocking question is open, an uncited claim is refused,
a difference needs the PM's confirmation, and outputs from another PRD version are refused. When
the PM has answered and confirmed, the stage finishes and its measures are recorded."""

from uuid import uuid4

import pytest

from src.business_services.readiness.readiness_service import ReadinessRefusedError
from src.business_services.gates.gate_decision_check_service import (
    ReadinessRequirement,
    SkeletonExemption,
)
from src.business_services.gates.signoff_service import READINESS_EXEMPTION_ROLE
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import PullRequestRef
from src.models.ledger_models import DecisionRecord, LedgerEntryType, RungType
from src.models.readiness_models import Difference, GroundedClaim
from src.models.signoff_models import GateIdType, GateRule
from tests.journeys.make_a_prd_engineering_ready.support import (
    OPTIONS,
    PRD_VERSION,
    PROGRAMME_REPOS,
    all_outputs,
    real_claims,
    new_issue,
    open_stage,
    question,
    refusals,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk


PULL = PullRequestRef(repo="mandate-sandbox-meta", number=7)


def _rule(gate: GateIdType) -> GateRule:
    return GateRule(
        gate=gate,
        branch="develop",
        rung=RungType.L0,
        holders=frozenset({"someone"}),
        artifact_paths=("docs/prd/x.md",),
    )


@pytest.mark.req("REQ-27")
@pytest.mark.req("REQ-28")
@pytest.mark.req("REQ-30")
@pytest.mark.req("REQ-31")
@pytest.mark.req("REQ-32")
@pytest.mark.req("REQ-33")
async def test_a_blocking_question_holds_the_stage_until_the_pm_answers(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
    repository_access: GitHubRepositoryAccessService,
) -> None:
    stage = await open_stage(postgres, paperclip, desk, board_user, repository_access)
    service, item = stage.service, stage.work_item_id

    # Readiness starts only on a validated PRD.
    with pytest.raises(ReadinessRefusedError):
        await service.begin(uuid4(), PRD_VERSION, stage.pinned)
    await service.begin(item, PRD_VERSION, stage.pinned)

    # A claim that cites nothing is refused.
    good = await real_claims(repository_access)
    with pytest.raises(ReadinessRefusedError) as uncited:
        await service.ground(
            item, PRD_VERSION, (*good, GroundedClaim(statement="it exists")), PROGRAMME_REPOS
        )
    assert uncited.value.code == "CLAIM_NOT_CITED"
    await service.ground(item, PRD_VERSION, good, PROGRAMME_REPOS)

    asked = await service.raise_question(
        item,
        PRD_VERSION,
        stage.pinned,
        "alpha",
        stage.issue_id,
        question("fan-out", stage.engineer),
        OPTIONS,
    )
    difference_issue = await new_issue(stage, "difference")
    difference = Difference(
        difference_id="fan-out-scope",
        intent="notify all followers",
        engineering_ready="notify active followers",
    )
    confirmation = await service.list_difference(
        item, PRD_VERSION, "alpha", stage.engineer, difference_issue, difference
    )
    await service.bind_outputs(item, PRD_VERSION, all_outputs())
    with pytest.raises(ReadinessRefusedError) as stale:
        await service.bind_outputs(item, PRD_VERSION, all_outputs("e" * 40))
    assert stale.value.code == "OUTPUT_FROM_OTHER_PRD_VERSION"

    # Open blocking question and unconfirmed difference hold the stage; acceptance is refused too.
    with pytest.raises(ReadinessRefusedError) as held:
        await service.finish(item, PRD_VERSION)
    assert "blocking question fan-out is open" in str(held.value)
    assert "fan-out-scope is not confirmed" in str(held.value)
    with pytest.raises(ReadinessRefusedError):
        await service.require_finished(item, PRD_VERSION)
    # The prd gate cannot pass for this item, and names why; other gates and other pulls differ.
    needed = ReadinessRequirement(service, {f"{PULL.repo}#{PULL.number}": item})
    check = stage.services.check
    refused = await check.readiness_failure(needed, PULL, _rule(GateIdType.PRD), PRD_VERSION, STAMP)
    assert refused is not None and "readiness has not finished" in refused.reason
    assert (
        await check.readiness_failure(needed, PULL, _rule(GateIdType.SPEC), PRD_VERSION, STAMP)
        is None
    )
    unknown = PullRequestRef(repo=PULL.repo, number=PULL.number + 1)
    unlinked = await check.readiness_failure(
        needed, unknown, _rule(GateIdType.PRD), PRD_VERSION, STAMP
    )
    assert unlinked is not None and "no work item" in unlinked.reason

    board_user.answer(stage.issue_id, asked.id, "fan-out", "active")
    assert await service.record_answer(item, PRD_VERSION, "alpha", "fan-out", asked) is True
    board_user.answer(difference_issue, confirmation.id, "fan-out-scope", "confirm")
    assert await service.record_difference_answer(
        item, PRD_VERSION, "alpha", "fan-out-scope", confirmation
    )

    measures = await service.finish(item, PRD_VERSION)
    assert (measures.rounds, measures.questions_per_round, measures.blocking_questions) == (
        1,
        (1,),
        1,
    )
    await service.require_finished(item, PRD_VERSION)
    assert (
        await check.readiness_failure(needed, PULL, _rule(GateIdType.PRD), PRD_VERSION, STAMP)
        is None
    )


@pytest.mark.req("REQ-28")
async def test_a_citation_that_does_not_resolve_is_refused_and_recorded(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
    repository_access: GitHubRepositoryAccessService,
) -> None:
    stage = await open_stage(postgres, paperclip, desk, board_user, repository_access)
    service, item = stage.service, stage.work_item_id
    await service.begin(item, PRD_VERSION, stage.pinned)
    (good,) = await real_claims(repository_access)
    cited = good.citations[0]
    bad = {
        "a file that is not there": cited.model_copy(update={"path": "no/such/file.py"}),
        "lines past the end": cited.model_copy(update={"start_line": 9000, "end_line": 9001}),
        "a commit that does not exist": cited.model_copy(update={"commit": "0" * 40}),
        "a repo outside the programme": cited.model_copy(update={"repo": "other-repo"}),
    }
    for name, citation in bad.items():
        claim = GroundedClaim(statement=name, citations=(citation,))
        with pytest.raises(ReadinessRefusedError) as refused:
            await service.ground(item, PRD_VERSION, (good, claim), PROGRAMME_REPOS)
        assert refused.value.code == "CITATION_NOT_RESOLVED", name
        assert name in str(refused.value)
    assert len(await refusals(stage, item)) == len(bad)
    assert not (await service.state(item, PRD_VERSION)).grounded
    await service.ground(item, PRD_VERSION, (good,), PROGRAMME_REPOS)
    assert (await service.state(item, PRD_VERSION)).grounded


@pytest.mark.req("REQ-27")
async def test_the_prd_gate_fails_closed_unless_readiness_is_wired_or_the_skeleton_is_exempt(
    postgres: PostgresService,
) -> None:
    check = Services(postgres).check
    rule, other_gate = _rule(GateIdType.PRD), _rule(GateIdType.SPEC)
    item = uuid4()
    exempt = SkeletonExemption(work_item_id=item, pull=PULL)

    # Nothing wired: the prd gate fails, and other gates are not asked.
    missing = await check.readiness_failure(None, PULL, rule, PRD_VERSION, STAMP)
    assert missing is not None and "readiness not wired" in missing.reason
    assert await check.readiness_failure(None, PULL, other_gate, PRD_VERSION, STAMP) is None

    # The exemption names one pull request; any other prd pull request still fails.
    elsewhere = PullRequestRef(repo=PULL.repo, number=PULL.number + 1)
    assert await check.readiness_failure(exempt, elsewhere, rule, PRD_VERSION, STAMP) is not None
    assert await check.readiness_failure(exempt, PULL, rule, PRD_VERSION, STAMP) is None

    # Using it is recorded with the work item id, once per head.
    assert await check.readiness_failure(exempt, PULL, rule, PRD_VERSION, STAMP) is None
    records = await _exemptions(postgres)
    assert len(records) == 1 and str(item) in records[0].reasons[0]


async def _exemptions(postgres: PostgresService) -> list[DecisionRecord]:
    async with postgres.get_session() as session:
        entries = await LedgerRepository().read_all(session)
    records = [
        DecisionRecord.model_validate(e.payload)
        for e in entries
        if e.entry_type == LedgerEntryType.DECISION
    ]
    return [r for r in records if r.role == READINESS_EXEMPTION_ROLE]
