"""Profiles per role are default deny, the GitHub profile takes only read tools, and the caller's
context is forwarded (HIR-03, HIR-04)."""

import pytest

from src.engine.hiring.tool_access_rules import (
    ToolMissingError,
    connection_link,
    forwarding_config,
    forwards_context,
    profile_key,
    uses_connection,
    wanted_entry_ids,
)
from src.models.hiring_models import ConnectionKeyType, ToolAccessSpec
from src.models.paperclip_models import CatalogEntry


def _entry(name: str, *, write: bool = False, status: str = "active") -> CatalogEntry:
    return CatalogEntry(
        id=f"id-{name}",
        tool_name=name,
        status=status,
        is_read_only=not write,
        is_write=write,
        is_destructive=False,
        risk_level="write" if write else "read",
    )


_CATALOG = [
    _entry("handoff", write=True),
    _entry("ask", write=True),
    _entry("old", status="removed"),
]
_GITHUB = [_entry("get_file_contents"), _entry("create_issue", write=True)]


@pytest.mark.req("HIR-03")
def test_a_profile_holds_only_the_role_tools() -> None:
    spec = ToolAccessSpec(mandate=("handoff",))
    assert wanted_entry_ids(spec, ConnectionKeyType.MANDATE, _CATALOG) == {"id-handoff"}
    assert wanted_entry_ids(ToolAccessSpec(), ConnectionKeyType.MANDATE, _CATALOG) == set()
    assert not uses_connection(ToolAccessSpec(), ConnectionKeyType.MANDATE)
    with pytest.raises(ToolMissingError):
        wanted_entry_ids(spec, ConnectionKeyType.MANDATE, [_entry("handoff", status="removed")])


@pytest.mark.req("HIR-04")
def test_the_github_profile_takes_no_write_tool() -> None:
    reads = ToolAccessSpec(github_reads=True)
    assert wanted_entry_ids(reads, ConnectionKeyType.GITHUB_READ, _GITHUB) == {
        "id-get_file_contents"
    }
    assert wanted_entry_ids(ToolAccessSpec(), ConnectionKeyType.GITHUB_READ, _GITHUB) == set()


def test_connections_and_profiles_are_named_by_deployment() -> None:
    assert (
        connection_link(ConnectionKeyType.GITHUB_READ, "http://h:8070/")
        == "http://h:8070/github/mcp"
    )
    assert (
        profile_key("verify", ConnectionKeyType.MANDATE, "engineer")
        == "mandate-verify-mandate-engineer"
    )
    config = forwarding_config({"url": "http://h/mcp"})
    assert config["url"] == "http://h/mcp" and forwards_context(config)
    assert not forwards_context({"headerPolicy": {"metadata": {"forward": ["agent_id"]}}})
