"""Journey: the PRD gate on a real sandbox pull request, as prayog-skills rc.5 walks it.

The author writes a candidate and the readiness papers, Mandate records the readiness facts from
the head, the PM promotes (the candidate becomes docs/prd/{id}.md), answers the blocking
question, and the sign drops the readiness papers in the same pull request. The check passes
only for the promoted PRD with no blocking question open, and the dropped papers change nothing
because the facts are read from the ledger.
"""

import pytest

from src.business_services.readiness.readiness_facts_service import ReadinessFactsRefusedError
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.postgres_service import PostgresService
from src.models.signoff_models import GateDecisionStateType
from tests.journeys.journey_support import SandboxGitHub
from tests.journeys.prd_gate_readiness.support import (
    CANDIDATE_PATH,
    META,
    OTHER_PATHS,
    PATHS,
    PRD_PATH,
    PRD_RULE,
    QUESTION,
    QUESTIONS_PATH,
    REPORT_PATH,
    PrdPull,
    Readiness,
)
from tests.journeys.sign_a_gate.support import STAMP, Services

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-123")
@pytest.mark.req("REQ-30")
@pytest.mark.req("REQ-32")
async def test_only_the_promoted_prd_with_every_blocking_question_answered_passes(
    postgres: PostgresService,
    github_app: GitHubAppService,
    sandbox_github: SandboxGitHub,
    author_token: str,
    signer_token: str,
    mandate_token: str,
) -> None:
    services = Services(postgres)
    readiness = Readiness(services)
    pull = PrdPull(
        sandbox_github.create_branch(META, "prd-gate-readiness"),
        author_token,
        signer_token,
        mandate_token,
    )
    prd = "# Journey PRD\n\nintent, requirements, journeys, constraints, open-questions.\n"
    pull.write(CANDIDATE_PATH, prd)
    pull.write(QUESTIONS_PATH, QUESTION.format(answer=""))
    head = pull.write(REPORT_PATH, "report: handover yes, red-team: skip\n")
    ref = pull.open()
    try:
        # Only a candidate is on the head: nothing is promoted, so nothing is recorded and the
        # gate cannot pass.
        with pytest.raises(ReadinessFactsRefusedError, match="unpromoted-prd"):
            await readiness.facts.record_facts(github_app, META, head, PATHS, STAMP)
        unpromoted = await services.check.preflight_failure(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert unpromoted is not None and unpromoted.startswith("unpromoted-prd"), unpromoted

        # Promote: the candidate is copied to the live path and the candidate folder deleted.
        pull.write(PRD_PATH, prd)
        head = pull.delete(CANDIDATE_PATH)
        unrecorded = await services.check.preflight_failure(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert unrecorded is not None and "no readiness facts" in unrecorded, unrecorded

        # Record from the head: the blocking question has no answer, so the gate is held.
        recorded = await readiness.facts.record_facts(github_app, META, head, PATHS, STAMP)
        assert recorded.mark == "untrusted" and recorded.unanswered_blocking == 1
        assert [option.id for option in recorded.questions[0].options] == ["A", "B"]
        held = await services.check.preflight_failure(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert held is not None and held.startswith("unanswered-blocking-question"), held
        assert "refused sign" not in held  # the question text is never echoed

        # The PM answers; Mandate records again; the gate is no longer held.
        head = pull.write(QUESTIONS_PATH, QUESTION.format(answer="A, leave it ready"))
        await readiness.facts.record_facts(github_app, META, head, PATHS, STAMP)
        assert (
            await services.check.preflight_failure(
                github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
            )
            is None
        )

        # The question record changes after the facts were recorded, while it is still on the
        # head: the facts are stale, and a blank answer is the skill's own refusal.
        head = pull.write(QUESTIONS_PATH, QUESTION.format(answer=""))
        blanked = await services.check.preflight_failure(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert blanked is not None, blanked
        assert blanked.startswith("unanswered-blocking-question"), blanked
        head = pull.write(QUESTIONS_PATH, QUESTION.format(answer="A, with other words"))
        reworded = await services.check.preflight_failure(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert reworded is not None and reworded.startswith("stale readiness facts"), reworded
        head = pull.write(QUESTIONS_PATH, QUESTION.format(answer="A, leave it ready"))
        assert (
            await services.check.preflight_failure(
                github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
            )
            is None
        )

        # A PRD that changes after the facts were recorded is not covered by them.
        head = pull.write(PRD_PATH, prd + "\nA new requirement.\n")
        changed = await services.check.preflight_failure(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert changed is not None and "no readiness facts" in changed, changed
        await readiness.facts.record_facts(github_app, META, head, PATHS, STAMP)

        # The sign drops the readiness papers in the same pull request, then the holder signs.
        pull.delete(QUESTIONS_PATH)
        head = pull.delete(REPORT_PATH)
        assert not pull.has_file(QUESTIONS_PATH, head) and pull.has_file(PRD_PATH, head)
        signed = pull.signer_signs_prd()
        assert signed == head

        unwired = await services.check.evaluate_and_post(github_app, ref, PRD_RULE, STAMP)
        assert unwired.state is GateDecisionStateType.FAILURE
        assert "readiness not wired" in unwired.reason, unwired.reason

        passed = await services.check.evaluate_and_post(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert passed.state is GateDecisionStateType.SUCCESS, passed.reason
        assert not pull.is_draft()

        # The PRD moves after the sign: the signoff no longer holds and the pull request is not
        # converted to draft.
        pull.write(PRD_PATH, prd + "\nMoved after the sign.\n")
        after = await services.check.evaluate_and_post(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert after.state is GateDecisionStateType.FAILURE
        assert not pull.is_draft()
    finally:
        pull.close()


@pytest.mark.req("REQ-29")
async def test_a_question_record_that_is_malformed_is_refused_and_nothing_is_recorded(
    postgres: PostgresService,
    github_app: GitHubAppService,
    sandbox_github: SandboxGitHub,
    author_token: str,
    signer_token: str,
    mandate_token: str,
) -> None:
    services = Services(postgres)
    readiness = Readiness(services)
    pull = PrdPull(
        sandbox_github.create_branch(META, "prd-gate-malformed"),
        author_token,
        signer_token,
        mandate_token,
    )
    prd = "# Journey PRD for a malformed record\n"
    pull.write(PRD_PATH, prd)
    head = pull.write(
        QUESTIONS_PATH, QUESTION.format(answer="A").replace("blocks: true", "blocks: yes")
    )
    ref = pull.open()
    try:
        with pytest.raises(ReadinessFactsRefusedError, match="malformed in blocks"):
            await readiness.facts.record_facts(github_app, META, head, PATHS, STAMP)
        reason = await services.check.preflight_failure(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert reason is not None and "no readiness facts" in reason, reason
        assert "readiness_facts" not in await services.entry_types()

        # No question record at all is refused too.
        head = pull.delete(QUESTIONS_PATH)
        with pytest.raises(ReadinessFactsRefusedError, match="cannot be read"):
            await readiness.facts.record_facts(github_app, META, head, PATHS, STAMP)
    finally:
        pull.close()


@pytest.mark.req("REQ-32")
async def test_facts_recorded_for_another_initiative_never_satisfy_this_gate(
    postgres: PostgresService,
    github_app: GitHubAppService,
    sandbox_github: SandboxGitHub,
    author_token: str,
    signer_token: str,
    mandate_token: str,
) -> None:
    services = Services(postgres)
    readiness = Readiness(services)
    pull = PrdPull(
        sandbox_github.create_branch(META, "prd-gate-other-initiative"),
        author_token,
        signer_token,
        mandate_token,
    )
    prd = "# Journey PRD shared by two initiatives\n"
    pull.write(PRD_PATH, prd)
    pull.write(OTHER_PATHS.prd_path, prd)
    pull.write(QUESTIONS_PATH, QUESTION.format(answer=""))
    head = pull.write(OTHER_PATHS.questions_path, QUESTION.format(answer="A"))
    ref = pull.open()
    try:
        recorded = await readiness.facts.record_facts(github_app, META, head, OTHER_PATHS, STAMP)
        assert recorded.initiative == OTHER_PATHS.initiative and recorded.unanswered_blocking == 0
        reason = await services.check.preflight_failure(
            github_app, ref, PRD_RULE, STAMP, readiness=readiness.requirement
        )
        assert reason is not None and "no readiness facts" in reason, reason
    finally:
        pull.close()
