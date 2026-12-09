"""The read-only GitHub front on the deployed Mandate (HIR-04): /github/mcp behind the connector
token, reads answered with the read App's token, a write tool unknown to the read-only server.
Runs under make verify (the github-mcp-server sidecar is reachable only from Mandate's API)."""

import json
import os
from pathlib import Path

import httpx
import pytest
from pydantic import JsonValue, TypeAdapter

from src.configs.secret_file import read_secret_file
from tests._helpers.ingress import ingress_url


def _token() -> str:
    return read_secret_file(Path(os.environ["MCP_CONNECTOR_TOKEN_FILE"])).get_secret_value()


def _headers(session: str | None = None) -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {_token()}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    return headers | ({"mcp-session-id": session} if session else {})


def _message(body: str) -> dict[str, JsonValue]:
    """The JSON-RPC message of a JSON or an event-stream reply."""
    text = next((line[5:] for line in body.splitlines() if line.startswith("data:")), body)
    return TypeAdapter(dict[str, JsonValue]).validate_json(text)


def _call(
    client: httpx.Client, method: str, params: dict[str, JsonValue], session: str | None
) -> tuple[dict[str, JsonValue], str | None]:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    response = client.post("/github/mcp", headers=_headers(session), content=body)
    assert response.status_code == 200, response.text
    return _message(response.text), response.headers.get("mcp-session-id", session)


def test_the_front_refuses_a_call_without_the_connector_token() -> None:
    response = httpx.post(f"{ingress_url()}/github/mcp", headers={"Authorization": "Bearer no"})
    assert response.status_code == 401


@pytest.mark.req("HIR-04")
def test_reads_work_and_a_write_tool_does_not_exist() -> None:
    with httpx.Client(base_url=ingress_url(), timeout=60) as client:
        hello: dict[str, JsonValue] = {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "mandate-verify", "version": "1"},
        }
        _, session = _call(client, "initialize", hello, None)
        listed, session = _call(client, "tools/list", {}, session)
        result = listed["result"]
        assert isinstance(result, dict) and isinstance(result["tools"], list)
        names = {str(tool["name"]) for tool in result["tools"] if isinstance(tool, dict)}
        assert "get_file_contents" in names
        assert not names & {"create_branch", "create_or_update_file", "merge_pull_request"}
        write, session = _call(
            client,
            "tools/call",
            {"name": "create_branch", "arguments": {"owner": "x", "repo": "y", "branch": "z"}},
            session,
        )
        assert "error" in write
        read, _ = _call(
            client,
            "tools/call",
            {
                "name": "get_file_contents",
                "arguments": {
                    "owner": "drivestream-lab",
                    "repo": "mandate-sandbox-meta",
                    "path": "README.md",
                },
            },
            session,
        )
        assert "result" in read
