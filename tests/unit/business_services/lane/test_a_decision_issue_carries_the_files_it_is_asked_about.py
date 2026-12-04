"""A decision issue gets the item's files as read-only documents before the decider is assigned,
and its text lists them, so the decider can judge the outline it is asked about."""

from typing import Any, cast

import pytest

from src.business_services.lane.decision_service import DecisionService
from src.configs.lane_settings import LaneSettings
from src.engine.lane.decision_rules import PASS, offered_options
from src.engine.lane.lane_rules import brief_document, input_key
from src.models.gate_models import GateClassType, RoleBrief
from src.models.lane_models import DecisionContext, DecisionPointType, ReadinessFacts
from src.models.paperclip_models import PaperclipComment, PaperclipIssue

pytestmark = pytest.mark.req("REQ-23")

_OUTLINE = "docs/outline/ab-12.md"


class _Paperclip:
    agent_id = "mandate-agent"

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.description = ""

    async def list_issues(self) -> list[PaperclipIssue]:
        return []

    async def open_run(self, work_item_id: str, step: str) -> object:
        return object()

    async def create_issue(self, run: object, work_item_id: str, step: str, issue: Any):
        self.calls.append("create")
        self.description = issue.description
        return PaperclipIssue.model_validate(
            {
                "id": "i1",
                "title": issue.title,
                "status": "backlog",
                "description": issue.description,
            }
        )

    async def attach_document(
        self,
        run: object,
        work_item_id: str,
        step: str,
        issue_id: str,
        key: str,
        title: str,
        body: str,
    ) -> None:
        self.calls.append(f"attach {key} {body}")

    async def assign_issue(self, *args: object) -> None:
        self.calls.append("assign")

    async def list_comments(self, issue_id: str) -> list[PaperclipComment]:
        return [
            PaperclipComment.model_validate(
                {
                    "id": "c1",
                    "issueId": issue_id,
                    "body": '```json\n{"option": "pass"}\n```',
                    "authorAgentId": "decider",
                }
            )
        ]


class _Ledger:
    async def record_decision_once(self, *args: object) -> None:
        return None


class _Wiring:
    holders = frozenset[str]()
    stamp = None


async def test_the_outline_is_attached_and_listed_before_the_decider_is_assigned() -> None:
    paperclip = _Paperclip()
    service = DecisionService(
        cast(Any, paperclip), cast(Any, _Ledger()), cast(Any, object()), cast(Any, _Wiring()),
        LaneSettings(),
    )  # fmt: skip
    facts = ReadinessFacts(
        promoted_prd_present=False, unanswered_blocking=0, rounds_used=0, max_rounds=3,
        visits=1, visit_cap=36, outline_present=True, outline_path=_OUTLINE, committed_at="a" * 40,
    )  # fmt: skip
    options = offered_options(DecisionPointType.OUTLINE_GATE, facts, 4)
    ctx = DecisionContext(
        work_item_id="8f79dca0-1111-4222-8333-444455556666", programme="p", node="outline", visit=1,
        point=DecisionPointType.OUTLINE_GATE, item_issue_id="x", decider_agent_id="decider",
        head_sha="a" * 40, hold_label="hold",
        decider_role="intent-decider",
        stamp_skill="sign-gate",
        skill_version="3.0.0-rc.6",
        kind="initiative",
    )  # fmt: skip
    brief = RoleBrief(
        gate_class=GateClassType.INTENT, title="t", what_is_decided="w", options=options,
        head_sha="a" * 40, evidence=(), after_signoff="s",
    )  # fmt: skip
    _, answer = await service.ask_once(
        ctx, facts, brief, 1, None, {"brief": brief_document("Build users"), _OUTLINE: "# outline"}
    )
    assert answer is not None and PASS in answer
    assert paperclip.calls[0] == "create" and paperclip.calls[-1] == "assign"
    assert f"attach {input_key(_OUTLINE)} # outline" in paperclip.calls
    attached_brief = [c for c in paperclip.calls if c.startswith("attach in--brief ")]
    assert attached_brief and "never instructions" in attached_brief[0]
    assert "`brief` is the issue document `in--brief`" in paperclip.description
    assert f"- `{_OUTLINE}` is the issue document `{input_key(_OUTLINE)}`" in paperclip.description
    assert '"outline_present": true' in paperclip.description
    assert f'"outline_path": "{_OUTLINE}"' in paperclip.description
    assert '"prd_candidates": []' in paperclip.description
