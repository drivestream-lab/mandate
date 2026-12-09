"""The GitHub front's header rules (HIR-04): the caller's Authorization never goes upstream."""

import pytest

from src.engine.github.front_rules import reply_headers, upstream_headers


@pytest.mark.req("HIR-04")
def test_upstream_gets_mcp_headers_and_the_read_token_never_the_callers() -> None:
    sent = upstream_headers(
        {
            "Authorization": "Bearer connector-token",
            "Content-Type": "application/json",
            "Mcp-Session-Id": "s1",
            "mcp-protocol-version": "2025-06-18",
            "x-paperclip-agent-id": "agent",
            "Cookie": "c",
        },
        "read-app-token",
    )
    assert sent == {
        "authorization": "Bearer read-app-token",
        "content-type": "application/json",
        "mcp-session-id": "s1",
        "mcp-protocol-version": "2025-06-18",
    }


def test_only_mcp_reply_headers_come_back() -> None:
    assert reply_headers(
        {"Content-Type": "text/event-stream", "Mcp-Session-Id": "s1", "Set-Cookie": "x"}
    ) == {"content-type": "text/event-stream", "mcp-session-id": "s1"}
