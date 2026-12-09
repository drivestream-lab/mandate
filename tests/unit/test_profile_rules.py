"""An agent's effective tools against its role's, and trust rules on ceiling tools (HIR-05)."""

import pytest

from src.engine.hiring.profile_rules import ceiling_trust_rules, profile_drift
from src.models.paperclip_models import AllowedTool, TrustRule


def _tool(connection: str, name: str) -> AllowedTool:
    return AllowedTool(id=f"{connection}-{name}", connection_id=connection, tool_name=name)


@pytest.mark.req("HIR-05")
def test_extra_tools_on_any_connection_and_missing_ones_are_named() -> None:
    wanted: dict[str, frozenset[str]] = {"m": frozenset({"handoff"}), "g": frozenset[str]()}
    drift = profile_drift(
        wanted, [_tool("m", "handoff"), _tool("m", "sign_gate"), _tool("x", "send")]
    )
    assert drift.extra == (("m", "sign_gate"), ("x", "send"))
    assert drift.missing == ()
    assert profile_drift(wanted, []).missing == (("m", "handoff"),)


@pytest.mark.req("CEL-02")
def test_a_trust_rule_on_a_ceiling_tool_is_found() -> None:
    rules = [
        TrustRule(id="r1", company_id="c", selectors={"catalogEntryId": "ceiling"}),
        TrustRule(id="r2", company_id="c", selectors={"catalogEntryId": "other"}),
    ]
    assert [r.id for r in ceiling_trust_rules(rules, ["ceiling"])] == ["r1"]
