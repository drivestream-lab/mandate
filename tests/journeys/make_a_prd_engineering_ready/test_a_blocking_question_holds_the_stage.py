"""Journey: the stage cannot finish while a blocking question is open, an uncited claim is refused,
a difference needs the PM's confirmation, and outputs from another PRD version are refused. When
the PM has answered and confirmed, the stage finishes and its measures are recorded."""

from uuid import uuid4

import pytest

from src.business_services.readiness.readiness_service import ReadinessRefusedError
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.readiness_models import Difference, GroundedClaim
from tests.journeys.make_a_prd_engineering_ready.support import (
    OPTIONS,
    PRD_VERSION,
    all_outputs,
    cited_claims,
    new_issue,
    open_stage,
    question,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.test_agents.conftest import AgentDesk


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
) -> None:
    stage = await open_stage(postgres, paperclip, desk, board_user)
    service, item = stage.service, stage.work_item_id

    # Readiness starts only on a validated PRD.
    with pytest.raises(ReadinessRefusedError):
        await service.begin(uuid4(), PRD_VERSION, stage.pinned)
    await service.begin(item, PRD_VERSION, stage.pinned)

    # A claim that cites nothing is refused.
    with pytest.raises(ReadinessRefusedError) as uncited:
        await service.ground(
            item, PRD_VERSION, (*cited_claims(), GroundedClaim(statement="it exists"))
        )
    assert uncited.value.code == "CLAIM_NOT_CITED"
    await service.ground(item, PRD_VERSION, cited_claims())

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

    board_user.answer(stage.issue_id, asked.id, "fan-out", "active")
    assert await service.record_answer(item, PRD_VERSION, "fan-out", asked) is True
    board_user.answer(difference_issue, confirmation.id, "fan-out-scope", "confirm")
    assert await service.record_difference_answer(item, PRD_VERSION, "fan-out-scope", confirmation)

    measures = await service.finish(item, PRD_VERSION)
    assert (measures.rounds, measures.questions_per_round, measures.blocking_questions) == (
        1,
        (1,),
        1,
    )
    await service.require_finished(item, PRD_VERSION)
