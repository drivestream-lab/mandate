"""Journey: at L2 Mandate's App signs only a gate whose other conditions already hold.

A PRD gate whose readiness is not wired cannot pass. Settling it records the deciding role's
approve as usual, yet the pull request gets no approved label, no Approve from Mandate's App and
stays a draft, and the outcome names readiness.
"""

from datetime import UTC, datetime

import pytest

from src.business_services.release.merge_service import MergeService, MergeStateType
from src.engine.gates.merge_rules import APPROVE_CHOICE, merge_decision_record
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.postgres_service import PostgresService
from src.models.ledger_models import RungType
from src.models.signoff_models import GateIdType, GateRule
from tests.journeys.journey_support import SandboxGitHub
from tests.journeys.release_a_wave.support import open_pull, pull_state
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.v3_signoff import ARTIFACT_PATH, journey_attestation

pytestmark = pytest.mark.gate_app_only

META = "mandate-sandbox-meta"


@pytest.mark.req("REQ-63")
async def test_settle_with_readiness_open_leaves_no_label_no_approve_and_the_pull_a_draft(
    postgres: PostgresService,
    github_app: GitHubAppService,
    sandbox_github: SandboxGitHub,
    author_token: str,
    signer_token: str,
    mandate_token: str,
) -> None:
    services = Services(postgres)
    app_login = await github_app.app_login()
    rule = GateRule(
        gate=GateIdType.PRD,
        branch="develop",
        rung=RungType.L2,
        holders=frozenset({app_login}),
        artifact_paths=(ARTIFACT_PATH,),
        deciding_role="journey-deciding-role",
    )
    branch = sandbox_github.create_branch(META, "settle-readiness-open")
    pull = open_pull(
        META,
        branch,
        author_token,
        signer_token,
        mandate_token,
        "[journey] settle with readiness open",
        True,
        "settle-readiness-open",
    )
    try:
        head = pull.head_sha()
        attestation = journey_attestation(
            META, pull.ref.number, head, rule.gate.value, mandate_token
        )
        await services.ledger.record_decision_once(
            merge_decision_record(rule, pull.ref, attestation, APPROVE_CHOICE, datetime.now(UTC)),
            STAMP,
            "the deciding role changed its decision",
        )
        merges = MergeService(services.check, services.ledger)
        outcome = await merges.settle(github_app, pull.ref, rule, STAMP)
        assert outcome.state is MergeStateType.CHECK_FAILED
        assert "readiness" in outcome.reason, outcome.reason

        after = await github_app.read_pull_request(pull.ref)
        assert rule.approved_label not in after.labels
        assert all(review.reviewer != app_login for review in after.reviews)
        assert after.is_draft
        assert pull_state(META, mandate_token, pull.ref.number) == "open"
    finally:
        pull.close()
