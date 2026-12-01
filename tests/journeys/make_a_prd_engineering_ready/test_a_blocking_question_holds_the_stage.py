"""Journey: the stage cannot finish while a blocking question is open, an uncited or unresolvable
claim is refused, a difference needs the PM's confirmation, outputs must exist at the PRD head with
the digest given, and a finished stage is closed. When the PM has answered and confirmed, the stage
finishes and its measures are recorded. A round past the contract's limit is recorded for
escalation. The PRD gate fails closed without readiness."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.business_services.gates.gate_decision_check_service import (
    ReadinessRequirement,
    SkeletonExemption,
)
from src.business_services.gates.signoff_service import READINESS_EXEMPTION_ROLE
from src.business_services.readiness.readiness_service import ReadinessRefusedError
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import PullRequestRef
from src.models.ledger_models import (
    DecisionOption,
    DecisionRecord,
    EvidenceReference,
    LedgerEntryType,
    RungType,
)
from src.models.readiness_models import CitationType, Difference, GroundedClaim
from src.models.signoff_models import MANDATE_ACTOR, WORK_ITEM_PIN_ROLE, GateIdType, GateRule
from tests.journeys.make_a_prd_engineering_ready.support import (
    OPTIONS,
    PROGRAMME_REPOS,
    Stage,
    new_issue,
    question,
    real_claims,
    refusals,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, Services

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
    stage: Stage,
    board_user: BoardUser,
    repository_access: GitHubRepositoryAccessService,
) -> None:
    service, item, head = stage.service, stage.work_item_id, stage.head

    # Readiness starts only on a validated PRD that is at the head it is for.
    with pytest.raises(ReadinessRefusedError):
        await service.begin(uuid4(), head, stage.pinned, stage.repo)
    with pytest.raises(ReadinessRefusedError) as elsewhere:
        await service.begin(item, "0" * 40, stage.pinned, stage.repo)
    assert elsewhere.value.code == "READINESS_NOT_STARTABLE"
    await service.begin(item, head, stage.pinned, stage.repo)

    # A claim that cites nothing is refused.
    good = await real_claims(repository_access)
    with pytest.raises(ReadinessRefusedError) as uncited:
        await service.ground(
            item, head, (*good, GroundedClaim(statement="it exists")), PROGRAMME_REPOS
        )
    assert uncited.value.code == "CLAIM_NOT_CITED"
    await service.ground(item, head, good, PROGRAMME_REPOS)

    asked = await service.raise_question(
        item,
        head,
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
        item, head, "alpha", stage.engineer, difference_issue, difference
    )

    # Outputs must exist at the PRD head with the digest given.
    missing = stage.outputs[0].model_copy(update={"path": "docs/readiness/not-there.md"})
    wrong = stage.outputs[1].model_copy(update={"digest": "a" * 64})
    for bad in (missing, wrong):
        with pytest.raises(ReadinessRefusedError) as unbound:
            await service.bind_outputs(item, head, stage.repo, (bad, *stage.outputs[2:]))
        assert unbound.value.code == "OUTPUT_NOT_AT_PRD_VERSION"
    other_version = stage.outputs[0].model_copy(update={"prd_version": "e" * 40})
    with pytest.raises(ReadinessRefusedError) as stale:
        await service.bind_outputs(item, head, stage.repo, (other_version, *stage.outputs[1:]))
    assert stale.value.code == "OUTPUT_FROM_OTHER_PRD_VERSION"
    await service.bind_outputs(item, head, stage.repo, stage.outputs)

    # Open blocking question and unconfirmed difference hold the stage; acceptance is refused too.
    with pytest.raises(ReadinessRefusedError) as held:
        await service.finish(item, head)
    assert "blocking question fan-out is open" in str(held.value)
    assert "fan-out-scope is not confirmed" in str(held.value)
    with pytest.raises(ReadinessRefusedError):
        await service.require_finished(item, head)
    # The prd gate cannot pass for this item, and names why; other gates and other pulls differ.
    needed = ReadinessRequirement(service, {f"{PULL.repo}#{PULL.number}": item})
    check = stage.services.check
    refused = await check.readiness_failure(needed, PULL, _rule(GateIdType.PRD), head, STAMP)
    assert refused is not None and "readiness has not finished" in refused.reason
    assert await check.readiness_failure(needed, PULL, _rule(GateIdType.SPEC), head, STAMP) is None
    unknown = PullRequestRef(repo=PULL.repo, number=PULL.number + 1)
    unlinked = await check.readiness_failure(needed, unknown, _rule(GateIdType.PRD), head, STAMP)
    assert unlinked is not None and "no work item" in unlinked.reason

    board_user.answer(stage.issue_id, asked.id, "fan-out", "active")
    assert await service.record_answer(item, head, "alpha", "fan-out", asked) is True
    board_user.answer(difference_issue, confirmation.id, "fan-out-scope", "confirm")
    assert await service.record_difference_answer(
        item, head, "alpha", "fan-out-scope", confirmation
    )

    measures = await service.finish(item, head)
    assert (measures.rounds, measures.questions_per_round, measures.blocking_questions) == (
        1,
        (1,),
        1,
    )
    await service.require_finished(item, head)
    assert await check.readiness_failure(needed, PULL, _rule(GateIdType.PRD), head, STAMP) is None

    # Finished means closed: nothing can be added for this PRD version afterwards.
    late_issue = await new_issue(stage, "late")
    with pytest.raises(ReadinessRefusedError) as late:
        await service.raise_question(
            item, head, stage.pinned, "alpha", late_issue, question("late", stage.engineer), OPTIONS
        )
    assert late.value.code == "READINESS_ALREADY_FINISHED"
    with pytest.raises(ReadinessRefusedError):
        await service.list_difference(
            item,
            head,
            "alpha",
            stage.engineer,
            late_issue,
            difference.model_copy(update={"difference_id": "late"}),
        )
    with pytest.raises(ReadinessRefusedError):
        await service.bind_outputs(item, head, stage.repo, stage.outputs)
    state = await service.state(item, head)
    assert [q.question.question_id for q in state.questions] == ["fan-out"]
    assert await service.unfinished_reason(item, head) is None


@pytest.mark.req("REQ-30")
async def test_rounds_past_the_contract_limit_are_recorded_for_escalation_once(
    stage: Stage, board_user: BoardUser
) -> None:
    service, item, head = stage.service, stage.work_item_id, stage.head
    await service.begin(item, head, stage.pinned, stage.repo)
    limit = stage.pinned.contract.defaults.max_rounds
    assert limit == 3

    for number in range(1, limit + 1):
        issue = await new_issue(stage, f"round-{number}")
        asked = await service.raise_question(
            item,
            head,
            stage.pinned,
            "alpha",
            issue,
            question(f"r{number}", stage.engineer),
            OPTIONS,
        )
        board_user.answer(issue, asked.id, f"r{number}", "active")
        assert await service.record_answer(item, head, "alpha", f"r{number}", asked)
        assert (await service.state(item, head)).escalated_rounds == ()

    # The fourth round is past the limit: recorded once, however many questions it holds.
    for name in ("r4a", "r4b"):
        issue = await new_issue(stage, name)
        await service.raise_question(
            item, head, stage.pinned, "alpha", issue, question(name, stage.engineer), OPTIONS
        )
    state = await service.state(item, head)
    assert {q.question.question_id: q.question.round for q in state.questions} == {
        "r1": 1, "r2": 2, "r3": 3, "r4a": 4, "r4b": 4,
    }  # fmt: skip
    assert state.escalated_rounds == (4,)


@pytest.mark.req("REQ-28")
async def test_a_citation_that_does_not_resolve_is_refused_and_recorded(
    stage: Stage, repository_access: GitHubRepositoryAccessService
) -> None:
    service, item, head = stage.service, stage.work_item_id, stage.head
    await service.begin(item, head, stage.pinned, stage.repo)
    (good,) = await real_claims(repository_access)
    cited = good.citations[0]
    bad = {
        "a file that is not there": cited.model_copy(update={"path": "no/such/file.py"}),
        "lines past the end": cited.model_copy(update={"start_line": 9000, "end_line": 9001}),
        "a start past the end": cited.model_copy(
            update={"type": CitationType.SERVICE_CATALOGUE, "start_line": 9000, "end_line": None}
        ),
        "a commit that does not exist": cited.model_copy(update={"commit": "0" * 40}),
        "a repo outside the programme": cited.model_copy(update={"repo": "other-repo"}),
    }
    for name, citation in bad.items():
        claim = GroundedClaim(statement=name, citations=(citation,))
        with pytest.raises(ReadinessRefusedError) as refused:
            await service.ground(item, head, (good, claim), PROGRAMME_REPOS)
        assert refused.value.code == "CITATION_NOT_RESOLVED", name
        assert name in str(refused.value)
    assert len(await refusals(stage, item)) == len(bad)
    assert not (await service.state(item, head)).grounded
    await service.ground(item, head, (good,), PROGRAMME_REPOS)
    assert (await service.state(item, head)).grounded


@pytest.mark.req("REQ-27")
async def test_the_prd_gate_fails_closed_unless_readiness_is_wired_or_the_skeleton_is_exempt(
    postgres: PostgresService,
) -> None:
    services = Services(postgres)
    check = services.check
    rule, other_gate = _rule(GateIdType.PRD), _rule(GateIdType.SPEC)
    item, head, issue_id, digest = uuid4(), "a" * 40, "issue-1", "c" * 64
    exempt = SkeletonExemption(item, PULL, issue_id, digest)

    # Nothing wired: the prd gate fails, and other gates are not asked.
    missing = await check.readiness_failure(None, PULL, rule, head, STAMP)
    assert missing is not None and "readiness not wired" in missing.reason
    assert await check.readiness_failure(None, PULL, other_gate, head, STAMP) is None

    # An exemption for an item the ledger never pinned as the skeleton's is refused.
    unpinned = await check.readiness_failure(exempt, PULL, rule, head, STAMP)
    assert unpinned is not None and "pinned walking skeleton" in unpinned.reason
    await services.ledger.append_decision(
        DecisionRecord(
            actor=MANDATE_ACTOR,
            role=WORK_ITEM_PIN_ROLE,
            rung=RungType.L2,
            options_offered=(DecisionOption(option_id="pinned", description="Pinned"),),
            choice="pinned",
            reasons=("the work item as filed",),
            evidence=(
                EvidenceReference(kind="work-item-digest", reference="issue", digest=digest),
            ),
            target_version=issue_id,
            workflow_version="journey",
            model_version="journey",
            decided_at=datetime.now(UTC),
        ),
        STAMP,
    )

    # The exemption names one pull request; any other prd pull request still fails.
    elsewhere = PullRequestRef(repo=PULL.repo, number=PULL.number + 1)
    assert await check.readiness_failure(exempt, elsewhere, rule, head, STAMP) is not None
    # A recheck never writes: without the event check's record it fails and records nothing.
    unrecorded = await check.readiness_failure(exempt, PULL, rule, head, STAMP, may_record=False)
    assert unrecorded is not None and "not recorded" in unrecorded.reason
    assert await _exemptions(postgres) == []
    # The event check passes it and records it once per head, with the work item id.
    assert await check.readiness_failure(exempt, PULL, rule, head, STAMP) is None
    assert await check.readiness_failure(exempt, PULL, rule, head, STAMP) is None
    records = await _exemptions(postgres)
    assert len(records) == 1 and str(item) in records[0].reasons[0]
    assert await check.readiness_failure(exempt, PULL, rule, head, STAMP, may_record=False) is None


async def _exemptions(postgres: PostgresService) -> list[DecisionRecord]:
    async with postgres.get_session() as session:
        entries = await LedgerRepository().read_all(session)
    records = [
        DecisionRecord.model_validate(e.payload)
        for e in entries
        if e.entry_type == LedgerEntryType.DECISION
    ]
    return [r for r in records if r.role == READINESS_EXEMPTION_ROLE]
