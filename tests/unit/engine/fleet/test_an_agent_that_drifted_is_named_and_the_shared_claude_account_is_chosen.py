"""What drifted on an agent, and which company-shared Claude account the Claude agents are bound to.
Pure rules: the service calls them, and their live proof is the probe run of the fleet."""

import pytest
from pydantic import JsonValue

from src.engine.fleet.reconcile_rules import (
    AiAccount,
    LiveAgent,
    SharedAccount,
    SharedAccountProblem,
    SharedAccountProblemType,
    WantedAgent,
    adapter_matches,
    agent_drift,
    choose_shared_account,
    repaired_runtime_config,
)
from src.models.fleet_models import AgentRights

pytestmark = pytest.mark.req("REQ-05")

_LEAST = AgentRights(
    can_create_agents=False,
    can_create_skills=False,
    can_assign_tasks=False,
    can_assign_tasks_to_agents=False,
    can_configure_other_agents=False,
    grants=frozenset(),
)


def _account(**changes: str) -> AiAccount:
    base = {
        "id": "conn-1",
        "grant_id": "grant-1",
        "provider": "anthropic",
        "method": "subscription",
        "ownership": "shared",
        "status": "connected",
    }
    return AiAccount.model_validate({**base, **changes})


def test_the_one_active_shared_anthropic_account_is_chosen_and_bound_as_shared() -> None:
    chosen = choose_shared_account(
        [
            _account(),
            _account(id="p", grant_id="pg", ownership="personal"),
            _account(id="o", grant_id="og", provider="openai"),
            _account(id="x", grant_id="xg", status="needs_attention"),
        ]
    )
    assert isinstance(chosen, SharedAccount)
    assert chosen.binding() == {
        "mode": "shared",
        "provider": "anthropic",
        "method": "subscription",
        "connectionId": "conn-1",
        "grantId": "grant-1",
    }


def test_no_shared_account_waits_for_a_person_and_two_are_refused_by_name() -> None:
    none = choose_shared_account([_account(ownership="personal")])
    assert isinstance(none, SharedAccountProblem)
    assert none.kind is SharedAccountProblemType.NONE
    assert none.kind.value == "create-company-shared-claude-account"
    two = choose_shared_account([_account(), _account(id="c2", grant_id="g2")])
    assert isinstance(two, SharedAccountProblem)
    assert two.kind.value == "ambiguous-shared-account"


def _claude(binding: dict[str, JsonValue] | None) -> WantedAgent:
    return WantedAgent(
        name="mandate-sandbox product-manager builder",
        runtime="claude_local",
        model="claude-haiku-5-5",
        adapter_config={},
        skills=frozenset({"a", "b"}),
        persona_hash="p" * 64,
        coordinator=False,
        binding=binding,
    )


def _live(**changes: object) -> LiveAgent:
    base: dict[str, object] = {
        "name": "mandate-sandbox product-manager builder",
        "adapter_type": "paperclip_runner",
        "adapter_config": {"acpxAgent": "claude", "model": "claude-haiku-5-5"},
        "runtime_config": {},
        "desired_skills": frozenset({"a", "b"}),
        "persona_hash": "p" * 64,
        "rights": _LEAST,
    }
    return LiveAgent.model_validate({**base, **changes})


_SHARED: dict[str, JsonValue] = {
    "mode": "shared",
    "provider": "anthropic",
    "method": "subscription",
    "connectionId": "conn-1",
    "grantId": "grant-1",
}


def _fields(live: LiveAgent, wanted: WantedAgent) -> set[str]:
    return {item.field for item in agent_drift(live, wanted)}


def test_an_agent_that_holds_its_configuration_has_no_drift() -> None:
    held = _live(runtime_config={"heartbeat": {"enabled": False}, "aiConnection": _SHARED})
    assert agent_drift(held, _claude(_SHARED)) == ()


def test_each_thing_that_drifted_is_named() -> None:
    wanted = _claude(_SHARED)
    held = {"aiConnection": _SHARED}
    assert _fields(_live(runtime_config=held, name="x builder 2"), wanted) == {"name"}
    assert _fields(
        _live(runtime_config=held, adapter_type="process", adapter_config={}), wanted
    ) >= {
        "runtime",
        "model",
    }
    assert _fields(
        _live(runtime_config=held, adapter_config={"acpxAgent": "claude", "model": "other"}), wanted
    ) == {"model"}
    assert _fields(_live(runtime_config=held, desired_skills=frozenset({"a"})), wanted) == {
        "skills"
    }
    assert _fields(_live(runtime_config=held, persona_hash="q" * 64), wanted) == {"persona"}
    loose = _LEAST.model_copy(update={"can_create_agents": True})
    assert _fields(_live(runtime_config=held, rights=loose), wanted) == {"rights"}


def test_a_personal_or_missing_binding_is_drift_and_is_repaired_to_the_shared_one() -> None:
    wanted = _claude(_SHARED)
    personal: dict[str, JsonValue] = {**_SHARED, "mode": "delegated"}
    for runtime_config in (
        {},
        {"aiConnection": personal},
        {"aiConnection": {"mode": "responsible_user"}},
    ):
        drift = agent_drift(_live(runtime_config=runtime_config), wanted)
        assert [d.field for d in drift] == ["ai-connection"] and drift[0].wanted == "shared"
        # What is recorded is the mode, never an id or a credential.
        assert "conn-1" not in drift[0].found
    kept = repaired_runtime_config({"heartbeat": {"enabled": False}}, wanted)
    assert kept == {"heartbeat": {"enabled": False}, "aiConnection": _SHARED}


def test_the_coordinator_holds_no_binding_and_its_runtime_config_is_emptied() -> None:
    coordinator = WantedAgent(
        name="coordinator",
        runtime="process",
        model=None,
        adapter_config={"command": "true"},
        skills=frozenset(),
        persona_hash=None,
        coordinator=True,
        binding=None,
    )
    rights = _LEAST.model_copy(
        update={
            "can_assign_tasks": True,
            "can_assign_tasks_to_agents": True,
            "grants": frozenset({"tasks:assign"}),
        }
    )
    held = _live(
        name="coordinator",
        adapter_type="process",
        adapter_config={"command": "true"},
        desired_skills=frozenset[str](),
        persona_hash=None,
        rights=rights,
        runtime_config={"aiConnection": {"mode": "delegated"}},
    )
    assert [d.field for d in agent_drift(held, coordinator)] == ["ai-connection"]
    assert repaired_runtime_config({"aiConnection": {"mode": "delegated"}}, coordinator) == {}
    # claude_local and the runner Paperclip makes of it are the same runtime.
    assert adapter_matches("paperclip_runner", {"acpxAgent": "claude"}, "claude_local")
    assert adapter_matches("paperclip_runner", {"acpxAgent": "codex"}, "codex_local")
    assert not adapter_matches("paperclip_runner", {"acpxAgent": "codex"}, "claude_local")
    assert not adapter_matches("claude_local", {}, "process")
