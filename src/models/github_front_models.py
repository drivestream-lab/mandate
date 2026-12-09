"""The read-only GitHub front's request and reply (ADR-004, ADR-005, HIR-04)."""

from pydantic import BaseModel, ConfigDict

FORWARDED_REQUEST_HEADERS = frozenset({"content-type", "accept", "last-event-id"})
"""Forwarded upstream with every mcp-* header; never the caller's Authorization."""
FORWARDED_REPLY_HEADERS = frozenset({"content-type", "mcp-session-id", "cache-control"})


class FrontRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    method: str
    headers: dict[str, str]
    content: bytes


class FrontReply(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status_code: int
    headers: dict[str, str]
    content: bytes
