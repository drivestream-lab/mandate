"""The connector gateway on the pinned build (ADR-004, ADR-010, D1, A4), with one real agent
run: the product-manager calls Mandate through the gateway as it would at work.

- The gateway timeout: a handoff on a paused initiative cannot run its check, so Mandate answers
  `queued` inside the gateway's tool timeout; after resume the call goes on in the workflow.
  (Inline answers through the gateway are shown by `ask` here and in test_nested_ask.)
- Ask-first: a temporary require_approval policy on `ask` for this one step opens an Action
  Request per call, and the agent's turn yields until a person decides. Approved, Paperclip
  executes the call itself and forwards `approved-action:<id>`, which Mandate records; declined,
  nothing runs. The board key approves and declines here, as a person would in the UI.
"""

import asyncio
import json
import time
import uuid

import httpx
import pytest
from pydantic import JsonValue, TypeAdapter

from src.business_services.handoff.handoff_service import HandoffService
from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.hiring_service import HiringService
from src.business_services.hiring.tool_access_service import ToolAccessService
from src.business_services.ledger.ledger_service import LedgerService
from src.business_services.operator.operator_service import OperatorService
from src.configs.programme_settings import ProgrammeSettings
from src.infra_services.paperclip_service import PaperclipError, PaperclipService
from src.infra_services.temporal_client_service import TemporalClientService
from src.models.hiring_models import ConnectionKeyType
from src.models.ledger_models import LedgerEntryType
from src.models.operator_models import TriggerRequest
from src.models.paperclip_models import IssueDraft, IssueStatusType, TreeControlModeType
from src.models.workflow_models import OperatorTriggerType, WorkflowStateType
from tests._helpers.agent_runs import agent_run
from tests._helpers.live_container import live_container
from tests._helpers.paperclip_reads import company_id, paperclip_client

_ASKER = "product-manager"
_TIMEOUT_SECONDS = 300
_QUIET_SECONDS = 15
_STEP = (
    "This is Mandate's native check of the gateway. Do nothing else, and do not change this "
    "issue's status.\n"
    "1. Call Mandate's `handoff` tool once with initiative `{initiative}`, step `write-outline` "
    "and handoff_path `docs/outline/{initiative}.md`.\n"
    "2. Post one comment with the handoff answer's status field verbatim, as "
    "`handoff status: <status>`.\n"
    "3. Call Mandate's `ask` tool with step `write-outline`, owner `head-of-product`, options "
    "`yes` and `no` and question `Native check {tag} A: approve me?`. It waits for a person's "
    "approval; do not retry it.\n"
    "4. When step 3 is decided, do not block this issue on the question, whatever the answer's "
    "next_lines say (this check overrides them): call `ask` once more, the same but with "
    "question `Native check {tag} B: decline me?`. Do not retry it.\n"
    "5. When step 4 is decided, end the turn. Do not block or finish this issue."
)

Json = dict[str, JsonValue]
_ROWS: TypeAdapter[list[Json]] = TypeAdapter(list[Json])
_ROW: TypeAdapter[Json] = TypeAdapter(Json)


def _requests(client: httpx.Client, status: str, issue_id: str) -> list[Json]:
    response = client.get(
        f"/companies/{company_id()}/tools/action-requests", params={"status": status}
    )
    response.raise_for_status()
    rows = _ROWS.validate_python(_ROW.validate_python(response.json())["actionRequests"])
    return [r for r in rows if issue_id in json.dumps(r)]


def _request_id(row: Json) -> str:
    return str(_ROW.validate_python(row["request"])["id"])


def _by_question(rows: list[Json], marker: str) -> Json:
    found = [r for r in rows if marker in json.dumps(r)]
    assert len(found) == 1, f"one action request for {marker}, found {len(found)}"
    return found[0]


async def _cancel_tree(paperclip: PaperclipService, root_id: str) -> None:
    """Cancel the check's tree; Paperclip may refuse while a run is still closing, so retry."""
    for attempt in range(3):
        try:
            await paperclip.hold_tree(root_id, TreeControlModeType.CANCEL, "native check cleanup")
            return
        except PaperclipError:
            if attempt == 2:
                raise
            await asyncio.sleep(10)


async def _await_request(issue_id: str, marker: str) -> Json:
    deadline = time.monotonic() + _TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        with paperclip_client() as board:
            found = [r for r in _requests(board, "pending", issue_id) if marker in json.dumps(r)]
        if found:
            return _by_question(found, marker)
        await asyncio.sleep(5)
    raise AssertionError(f"no action request for {marker} within {_TIMEOUT_SECONDS} s")


async def _await_questions(ledger: LedgerService, programme: str, issue_id: str) -> list[str]:
    deadline = time.monotonic() + 60
    while True:
        asked = [
            str(e.payload.get("gateway_session"))
            for e in await ledger.programme_entries(programme)
            if e.entry_type is LedgerEntryType.QUESTION_ASKED
            and e.payload.get("asking_issue") == issue_id
        ]
        if asked or time.monotonic() > deadline:
            return asked
        await asyncio.sleep(3)


@agent_run
@pytest.mark.req("HIR-03")
async def test_a_paused_handoff_is_queued_and_ask_first_runs_only_on_approve() -> None:
    async with live_container() as container:
        paperclip = container.get(PaperclipService)
        loaded = container.get(HiringManifestService).load()
        hired = await container.get(HiringService).hire_agents(loaded)
        agent_ids = {a.persona: a.agent_id for a in hired.agents}
        access = await container.get(ToolAccessService).register(loaded, agent_ids)
        mandate_id = access.connections[ConnectionKeyType.MANDATE]
        ask_entry = next(
            e for e in await paperclip.connection_catalog(mandate_id) if e.tool_name == "ask"
        )
        operator = container.get(OperatorService)
        tag = uuid.uuid4().hex[:6]
        initiative = f"INIT-NATIVE-{tag.upper()}"
        why = TriggerRequest(operator="mandate-native-check", reason="native gateway check")
        handoff = container.get(HandoffService)
        await container.get(TemporalClientService).start_initiative(
            handoff.initiative_input(initiative)
        )
        paused = await operator.trigger(initiative, OperatorTriggerType.PAUSE, why)
        assert paused.workflow.state is WorkflowStateType.PAUSED

        root = await paperclip.create_issue(
            IssueDraft(title=f"mandate native gateway check {tag}", status=IssueStatusType.BACKLOG)
        )
        policy_id: str | None = None
        try:
            lane = await paperclip.create_child_issue(
                root.id, IssueDraft(title="pm-lane", status=IssueStatusType.BACKLOG)
            )
            step = await paperclip.create_child_issue(
                lane.id,
                IssueDraft(
                    title=f"write-outline (native gateway check {tag})",
                    status=IssueStatusType.BACKLOG,
                ),
            )
            policy = await paperclip.create_policy(
                {
                    "name": f"native check {tag}: ask first on one step",
                    "policyType": "require_approval",
                    "priority": 1,
                    "enabled": True,
                    "selectors": {"catalogEntryId": ask_entry.id, "issueId": step.id},
                }
            )
            policy_id = policy.id
            await paperclip.assign_issue(
                step.id, agent_ids[_ASKER], _STEP.format(initiative=initiative, tag=tag)
            )

            pending_a = await _await_request(step.id, f"{tag} A:")
            comments = " ".join(c.body for c in await paperclip.comments(step.id))
            assert "handoff status: queued" in comments, comments[:500]
            position = await operator.position(initiative)
            assert position.workflow.tool_calls == 1, "the call waits in the paused workflow"

            with paperclip_client() as board:
                approved = board.post(
                    f"/tool-gateway/action-requests/{_request_id(pending_a)}/approve",
                    json={"companyId": company_id()},
                )
            assert approved.status_code == 200, f"{approved.status_code} {approved.text[:300]}"
            ledger = container.get(LedgerService)
            programme = ProgrammeSettings.get_instance().name
            asked = await _await_questions(ledger, programme, step.id)
            assert asked == [f"approved-action:{_request_id(pending_a)}"], asked

            pending_b = await _await_request(step.id, f"{tag} B:")
            with paperclip_client() as board:
                declined = board.post(
                    f"/tool-gateway/action-requests/{_request_id(pending_b)}/decline",
                    json={"companyId": company_id(), "reason": "native check: declined"},
                )
            assert declined.status_code == 200, f"{declined.status_code} {declined.text[:300]}"
            await asyncio.sleep(_QUIET_SECONDS)
            questions = await paperclip.children(step.id)
            assert len(questions) == 1 and f"{tag} A:" in questions[0].title
            assert await _await_questions(ledger, programme, step.id) == asked
            with paperclip_client() as board:
                assert _by_question(_requests(board, "rejected", step.id), f"{tag} B:")

            resumed = await operator.trigger(initiative, OperatorTriggerType.RESUME, why)
            assert resumed.workflow.state is WorkflowStateType.RUNNING
        finally:
            if policy_id is not None:
                await paperclip.delete_policy(policy_id)
            await operator.trigger(initiative, OperatorTriggerType.STOP, why)
            await _cancel_tree(paperclip, root.id)
