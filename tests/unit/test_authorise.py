"""authorise at an open_pr node (HND-02, HND-04): only the step's authoriser, from its issue, at
an external action; the pull request's body is Mandate's own composition."""

import pytest

from src.engine.handoff.entitlement_rules import authorise_refusal
from src.engine.handoff.pull_request_rules import pull_request_body
from src.models.initiative_models import DeliverableKindType, OpenStep
from src.models.tool_models import MANDATE_TOOLS, AuthoriseDecisionType, GatewayPolicyType
from src.models.workflow_models import AuthoriseCall

_STEP = OpenStep(
    issue_id="issue-9",
    identifier="MAN-9",
    node="prd-pr-action",
    round=1,
    persona="senior-product-manager",
    agent_id="agent-spm",
    deliverable=DeliverableKindType.DECISION_COMMENT,
    external_action=True,
)
_CALL = AuthoriseCall(
    initiative="INIT-X-1",
    step="prd-pr-action",
    decision=AuthoriseDecisionType.AUTHORISE,
    reason="the PRD is ready",
    agent_id="agent-spm",
    issue_id="issue-9",
)


@pytest.mark.req("HND-04")
def test_only_the_authoriser_of_the_open_action_may_authorise() -> None:
    assert authorise_refusal(_STEP, True, _CALL) is None
    assert authorise_refusal(_STEP, False, _CALL) is not None, "not an external action"
    assert authorise_refusal(None, False, _CALL) is not None
    for change in ({"agent_id": "agent-pm"}, {"issue_id": "issue-1"}, {"step": "write-prd"}):
        assert authorise_refusal(_STEP, True, _CALL.model_copy(update=change)) is not None


@pytest.mark.req("HND-04")
def test_the_pull_request_body_carries_artifact_changes_checks_and_authoriser() -> None:
    artifact = "\n".join(f"line {n}" for n in range(80))
    body = pull_request_body(
        "INIT-X-1",
        "docs/prd/INIT-X-1.md",
        artifact,
        [("added", "docs/prd/INIT-X-1.md"), ("removed", "docs/outline/INIT-X-1.md")],
        "`check.py write-prd INIT-X-1`: PASS at abc123",
        "senior-product-manager (agent-spm)",
        "the PRD is ready",
    )
    assert "> line 0" in body and "> line 59" in body and "> line 60" not in body
    assert "20 more lines" in body
    assert "- removed: `docs/outline/INIT-X-1.md`" in body
    assert "PASS at abc123" in body
    assert "senior-product-manager (agent-spm): the PRD is ready" in body


def test_authorise_is_an_open_world_tool_allowed_by_the_gateway() -> None:
    tool = next(t for t in MANDATE_TOOLS if t.name == "authorise")
    assert tool.gateway_policy is GatewayPolicyType.ALLOW and tool.open_world
