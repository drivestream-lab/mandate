"""Journey: a pull request that is not the one gate of one work item fails the check, by name.

A person's branch into develop has no ledger work item behind it: the gate cannot be read from a
label or a title, so the check fails with "no single gate" and nothing is recorded in the ledger.
"""

import pytest

from src.engine.gates.gate_decision_rules import NO_SINGLE_GATE
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.postgres_service import PostgresService
from src.models.signoff_models import GateDecisionStateType
from tests.journeys.sign_a_gate.conftest import SandboxDesk
from tests.journeys.sign_a_gate.support import STAMP, Services

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-63")
async def test_a_persons_branch_into_develop_fails_the_check_with_no_single_gate(
    postgres: PostgresService, github_app: GitHubAppService, sandbox_desk: SandboxDesk
) -> None:
    services = Services(postgres, github_app)
    pull = sandbox_desk.open_pull_request("no-item-behind-it")

    outcome = await services.check.evaluate_and_post(github_app, pull.ref, STAMP)

    assert outcome.state is GateDecisionStateType.FAILURE
    assert outcome.reason == NO_SINGLE_GATE
    posted = pull.gate_decision("failure")
    assert posted is not None and posted.state == "failure"
    assert posted.description == NO_SINGLE_GATE
    assert "gate_step" not in await services.entry_types()
