"""Effective-profile checks (HIR-05, CEL-02): an agent's effective tools against its role's, and
trust rules that would open the ceiling. Pure."""

from collections.abc import Iterable, Mapping

from src.models.hiring_models import ProfileDrift
from src.models.paperclip_models import AllowedTool, TrustRule


def profile_drift(
    wanted: Mapping[str, frozenset[str]], allowed: Iterable[AllowedTool]
) -> ProfileDrift:
    """wanted: tool names by connection id. Any allowed tool not wanted is extra, on any
    connection; any wanted tool not allowed is missing."""
    held = {(tool.connection_id, tool.tool_name) for tool in allowed}
    declared = {(connection, name) for connection, names in wanted.items() for name in names}
    return ProfileDrift(
        extra=tuple(sorted(held - declared)), missing=tuple(sorted(declared - held))
    )


def ceiling_trust_rules(
    rules: Iterable[TrustRule], ceiling_entry_ids: Iterable[str]
) -> list[TrustRule]:
    """Trust rules that select a ceiling tool's catalog entry (D24: refused at readiness)."""
    ceiling = set(ceiling_entry_ids)
    return [r for r in rules if r.selectors.get("catalogEntryId") in ceiling]
