"""Mandate's MCP interface in process (ADR-004): the connector guard, the declared tools with
their annotations, and handoff answered through the initiative workflow. Settings from
.env.verify; the connector token is a temporary file. ask is called live in the native suite."""

import json
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from pydantic import JsonValue, TypeAdapter

from src.api.mcp.connector_guard import ConnectorGuard
from src.api.mcp.mcp_server import build_mcp_server
from src.business_services.handoff.ask_service import AskService
from src.business_services.handoff.handoff_service import HandoffService
from src.configs.mcp_settings import McpSettings
from src.models.tool_models import MANDATE_TOOLS, HandoffRefusalType, HandoffStatusType
from tests._helpers.live_container import live_container
from tests._helpers.live_handoff import live_handoff

_TOKEN = "integration-connector-token"
_HEADERS = {
    "Authorization": f"Bearer {_TOKEN}",
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
    "Host": "127.0.0.1:8000",
}


@asynccontextmanager
async def mcp_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[httpx.AsyncClient]:
    """The MCP app over ASGI; every initiative workflow it started is terminated at the end. A
    context manager, not a fixture: the session manager's task group must open and close in the
    test's own task."""
    token_file = tmp_path / "connector-token"
    token_file.write_text(f"{_TOKEN}\n", encoding="utf-8")
    monkeypatch.setenv("MCP_CONNECTOR_TOKEN_FILE", str(token_file))
    async with live_container() as container, live_handoff(tmp_path, monkeypatch) as temporal:
        server = build_mcp_server(
            HandoffService(temporal), container.get(AskService), McpSettings.get_instance()
        )
        app = ConnectorGuard(server.streamable_http_app(), _TOKEN)
        async with server.session_manager.run():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000", timeout=120
            ) as client:
                yield client
        programme = HandoffService(temporal).initiative_input("x").programme
        async for execution in temporal.client.list_workflows(
            f'TaskQueue="{temporal.task_queue}" AND ExecutionStatus="Running"'
        ):
            await temporal.client.get_workflow_handle(execution.id).terminate(
                reason=f"integration test cleanup ({programme})"
            )


async def _rpc(
    client: httpx.AsyncClient, method: str, params: dict[str, JsonValue]
) -> dict[str, JsonValue]:
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    response = await client.post("/mcp", headers=_HEADERS, content=json.dumps(body))
    assert response.status_code == 200, response.text
    reply = TypeAdapter(dict[str, JsonValue]).validate_json(response.content)
    result = reply.get("result")
    assert isinstance(result, dict), reply
    return result


async def test_a_call_without_the_connector_token_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with mcp_client(tmp_path, monkeypatch) as mcp:
        response = await mcp.post("/mcp", headers={**_HEADERS, "Authorization": "Bearer wrong"})
    assert response.status_code == 401


@pytest.mark.req("HIR-03")
async def test_every_tool_is_listed_with_its_annotations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with mcp_client(tmp_path, monkeypatch) as mcp:
        listed = await _rpc(mcp, "tools/list", {})
    tools = listed["tools"]
    assert isinstance(tools, list)
    by_name = {str(tool["name"]): tool for tool in tools if isinstance(tool, dict)}
    assert set(by_name) == {declaration.name for declaration in MANDATE_TOOLS}
    for declaration in MANDATE_TOOLS:
        annotations = by_name[declaration.name]["annotations"]
        assert isinstance(annotations, dict)
        assert annotations["readOnlyHint"] is declaration.read_only
        assert annotations["destructiveHint"] is declaration.destructive
        assert annotations["idempotentHint"] is declaration.idempotent
        assert annotations["openWorldHint"] is declaration.open_world


@pytest.mark.req("HND-01")
async def test_handoff_is_answered_with_check_py_findings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initiative = f"INIT-MCP-{uuid.uuid4().hex[:6].upper()}"
    # The first call clones the desk and may answer `queued`; the second finds the desk ready.
    arguments: dict[str, JsonValue] = {
        "initiative": initiative,
        "step": "write-outline",
        "handoff_path": f"docs/outline/{initiative}.md",
    }
    answer: dict[str, JsonValue] = {}
    async with mcp_client(tmp_path, monkeypatch) as mcp:
        for _ in range(3):
            result = await _rpc(mcp, "tools/call", {"name": "handoff", "arguments": arguments})
            structured = result["structuredContent"]
            assert isinstance(structured, dict)
            answer = structured
            if answer["status"] != HandoffStatusType.QUEUED.value:
                break
    assert answer["status"] == HandoffStatusType.REFUSED.value
    assert answer["refusal"] == HandoffRefusalType.CHECK_FAILED.value
    assert answer["findings"]
