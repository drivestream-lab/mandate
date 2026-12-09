"""Mandate's connections, tool profiles and gateway policies, as the manifest wants them (HIR-03,
HIR-04, ADR-004). Pure: the caller reads the catalog and writes Paperclip."""

from collections.abc import Iterable

from pydantic import JsonValue

from src.models.hiring_models import ConnectionKeyType, ToolAccessSpec
from src.models.paperclip_models import CatalogEntry

ACTIVE = "active"
CONNECTION_PATHS: dict[ConnectionKeyType, str] = {
    ConnectionKeyType.MANDATE: "/mcp",
    ConnectionKeyType.GITHUB_READ: "/github/mcp",
}
FORWARDED_CONTEXT: tuple[str, ...] = (
    "company_id",
    "agent_id",
    "issue_id",
    "run_id",
    "correlation_id",
    "gateway_session_id",
)
"""The caller headers the gateway forwards to Mandate (x-paperclip-*), read behind the token."""


class ToolMissingError(LookupError):
    """A tool the manifest gives a persona is not in the connection's active catalog."""


def connection_name(key: ConnectionKeyType, label: str) -> str:
    if key is ConnectionKeyType.MANDATE:
        return f"Mandate ({label})"
    return f"Mandate GitHub read-only ({label})"


def connection_link(key: ConnectionKeyType, base_url: str) -> str:
    return base_url.rstrip("/") + CONNECTION_PATHS[key]


def profile_key(label: str, key: ConnectionKeyType, persona: str) -> str:
    return f"mandate-{label}-{key.value}-{persona}"


def policy_name(label: str, subject: str) -> str:
    return f"Mandate ({label}): {subject}"


def uses_connection(spec: ToolAccessSpec, key: ConnectionKeyType) -> bool:
    return bool(spec.mandate) if key is ConnectionKeyType.MANDATE else spec.github_reads


def wanted_entry_ids(
    spec: ToolAccessSpec, key: ConnectionKeyType, catalog: Iterable[CatalogEntry]
) -> frozenset[str]:
    """The catalog entries a persona's profile includes on one connection; default deny."""
    active = [entry for entry in catalog if entry.status == ACTIVE]
    if key is ConnectionKeyType.GITHUB_READ:
        if not spec.github_reads:
            return frozenset()
        return frozenset(e.id for e in active if not e.is_write and not e.is_destructive)
    by_name = {entry.tool_name: entry.id for entry in active}
    missing = sorted(set(spec.mandate) - set(by_name))
    if missing:
        raise ToolMissingError(f"not in Mandate's active catalog: {', '.join(missing)}")
    return frozenset(by_name[name] for name in spec.mandate)


def forwarding_config(config: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """The connection's config with the caller's context forwarded on every call."""
    forwarded: dict[str, JsonValue] = dict(config)
    forwarded["headerPolicy"] = {"metadata": {"forward": list[JsonValue](FORWARDED_CONTEXT)}}
    return forwarded


def forwards_context(config: dict[str, JsonValue]) -> bool:
    policy = config.get("headerPolicy")
    if not isinstance(policy, dict):
        return False
    metadata = policy.get("metadata")
    if not isinstance(metadata, dict):
        return False
    forward = metadata.get("forward")
    return isinstance(forward, list) and set(FORWARDED_CONTEXT) <= {
        f for f in forward if isinstance(f, str)
    }
