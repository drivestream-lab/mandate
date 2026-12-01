"""Journey: an attested Approve from an identity that does not hold the gate does not pass.

Mandate's own App is the non-holder: it approves with a correct attestation, and the check
still fails and nothing is recorded in the ledger.
"""

import pytest

from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.postgres_service import PostgresService
from src.models.signoff_models import GateDecisionStateType
from tests.journeys.sign_a_gate.conftest import GATE_RULE, L0_GATE_RULE, REPO, SandboxDesk
from tests.journeys.v3_signoff import ARTIFACT_PATH, file_digest_at
from tests.journeys.sign_a_gate.support import STAMP, Services

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-40")
async def test_label_ready_and_attested_approve_from_a_non_holder_fails_the_check(
    postgres: PostgresService, github_app: GitHubAppService, sandbox_desk: SandboxDesk
) -> None:
    services = Services(postgres)
    pull = sandbox_desk.open_pull_request("not-the-holder")
    pull.signer_labels()
    pull.signer_marks_ready()
    pull.mandate_approves()

    outcome = await services.check.evaluate_and_post(github_app, pull.ref, GATE_RULE, STAMP)

    assert outcome.state is GateDecisionStateType.FAILURE
    assert "does not hold the gate" in outcome.reason
    posted = pull.gate_decision()
    assert posted is not None and posted.state == "failure"
    assert await services.entry_types() == []


@pytest.mark.req("REQ-40")
async def test_an_apps_correct_attested_approve_on_an_l0_gate_is_refused(
    postgres: PostgresService, github_app: GitHubAppService, sandbox_desk: SandboxDesk
) -> None:
    services = Services(postgres)
    pull = sandbox_desk.open_pull_request("app-on-l0")
    pull.signer_signs()

    refused = await services.check.evaluate_and_post(github_app, pull.ref, L0_GATE_RULE, STAMP)
    passed = await services.check.evaluate_and_post(github_app, pull.ref, GATE_RULE, STAMP)

    assert refused.state is GateDecisionStateType.FAILURE
    assert "decided by a person" in refused.reason
    assert passed.state is GateDecisionStateType.SUCCESS


@pytest.mark.req("REQ-42")
async def test_an_approve_whose_digest_is_not_the_files_digest_at_the_head_fails_and_records_nothing(
    postgres: PostgresService,
    github_app: GitHubAppService,
    sandbox_desk: SandboxDesk,
    signer_token: str,
) -> None:
    services = Services(postgres)
    pull = sandbox_desk.open_pull_request("wrong-digest")
    pull.signer_labels()
    pull.signer_marks_ready()
    real = file_digest_at(REPO, signer_token, ARTIFACT_PATH, pull.head_sha())
    pull.review(signer_token, "APPROVE", pull.attestation().replace(real, "f" * 64))

    outcome = await services.check.evaluate_and_post(github_app, pull.ref, GATE_RULE, STAMP)

    assert outcome.state is GateDecisionStateType.FAILURE
    assert "digests do not hold" in outcome.reason and ARTIFACT_PATH in outcome.reason
    assert await services.entry_types() == []
