"""Which headers the read-only GitHub front passes each way (HIR-04): upstream, content
negotiation and every mcp-* header, with the read App's token in place of the caller's
Authorization; back, only what MCP needs."""

from src.models.github_front_models import FORWARDED_REPLY_HEADERS, FORWARDED_REQUEST_HEADERS


def upstream_headers(headers: dict[str, str], token: str) -> dict[str, str]:
    kept = {
        name: value
        for name, value in ((n.lower(), v) for n, v in headers.items())
        if name in FORWARDED_REQUEST_HEADERS or name.startswith("mcp-")
    }
    return kept | {"authorization": f"Bearer {token}"}


def reply_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        name: value
        for name, value in ((n.lower(), v) for n, v in headers.items())
        if name in FORWARDED_REPLY_HEADERS
    }
