"""handoff's answer from a check.py run (HND-01), and the caller headers read into a model."""

from src.api.mcp.mcp_server import caller_context
from src.engine.handoff_rules import handoff_answer
from src.models.desk_models import (
    CheckFinding,
    CheckHandoff,
    CheckResult,
    CheckRun,
    CheckUsageRefusal,
    CheckVerdictType,
)
from src.models.tool_models import (
    MANDATE_TOOLS,
    CallerContext,
    GatewayPolicyType,
    HandoffRefusalType,
    HandoffStatusType,
)


def _run(
    verdict: CheckVerdictType, handoff_path: str | None = "docs/outline/INIT-1.md"
) -> CheckRun:
    result = CheckResult(
        schema_version=1,
        node="write-outline",
        kind="step",
        id="INIT-1",
        validator="outline",
        verdict=verdict,
        findings=(
            [CheckFinding(code="x", message="fix x")] if verdict is CheckVerdictType.FAIL else []
        ),
        outcome=None,
        handoff=CheckHandoff(path=handoff_path, artifact="outline") if handoff_path else None,
        next=["Next: write-prd"],
        drop=[],
        accepted_risks=[],
    )
    return CheckRun(result=result, usage_refusal=None, duration_ms=5)


def test_a_pass_on_the_named_path_is_accepted_and_dot_slash_is_the_same_path() -> None:
    answer = handoff_answer(
        "INIT-1", "write-outline", "./docs/outline/INIT-1.md", _run(CheckVerdictType.PASS)
    )
    assert answer.status is HandoffStatusType.ACCEPTED
    assert answer.next_lines == ["Next: write-prd"]


def test_a_fail_is_refused_with_the_findings() -> None:
    answer = handoff_answer(
        "INIT-1", "write-outline", "docs/outline/INIT-1.md", _run(CheckVerdictType.FAIL)
    )
    assert answer.refusal is HandoffRefusalType.CHECK_FAILED
    assert [f.code for f in answer.findings] == ["x"]


def test_a_pass_on_another_path_is_refused() -> None:
    answer = handoff_answer("INIT-1", "write-outline", "docs/other.md", _run(CheckVerdictType.PASS))
    assert answer.refusal is HandoffRefusalType.HANDOFF_PATH_MISMATCH


def test_a_usage_refusal_is_an_unknown_step() -> None:
    run = CheckRun(
        result=None, usage_refusal=CheckUsageRefusal(message="no validator"), duration_ms=1
    )
    answer = handoff_answer("INIT-1", "nope", None, run)
    assert answer.refusal is HandoffRefusalType.UNKNOWN_STEP
    assert answer.findings[0].message == "no validator"


def test_only_known_caller_headers_are_read() -> None:
    caller = caller_context(
        {
            "x-paperclip-agent-id": "agent",
            "X-Paperclip-Issue-Id": "issue",
            "x-paperclip-something-new": "ignored",
            "authorization": "Bearer never-read",
        }
    )
    assert caller == CallerContext(agent_id="agent", issue_id="issue")


def test_every_tool_declares_a_gateway_policy() -> None:
    assert all(isinstance(tool.gateway_policy, GatewayPolicyType) for tool in MANDATE_TOOLS)
