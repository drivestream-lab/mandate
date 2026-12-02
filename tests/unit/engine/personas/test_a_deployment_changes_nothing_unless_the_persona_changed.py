"""The deployment rule: same version and content, same agent, already in place means no change;
a new version, a moved agent or a drifted agent is deployed; changed text under an old version and
an older version are refused. A pure function of the persona, the ledger's latest entry and what
the agent holds now."""

import pytest

from src.engine.personas.persona_rules import (
    PersonaRefusedError,
    agent_for,
    check_mapping,
    content_hash,
    plan_deployment,
    read_persona_agent_map,
)
from src.models.persona_models import (
    Persona,
    PersonaAgentMap,
    PersonaDeployActionType,
    PersonaStamp,
    PersonaStanceType,
)

pytestmark = pytest.mark.req("REQ-05")

_AGENT = "agent-1"


def _persona(version: str = "0.1.0", text: str = "text") -> Persona:
    return Persona(
        role="product-manager",
        stance=PersonaStanceType.BUILDER,
        version=version,
        file_name="product-manager.builder.md",
        content=text,
        content_hash=content_hash(text),
    )


def _recorded(version: str = "0.1.0", text: str = "text") -> PersonaStamp:
    return PersonaStamp(
        role="product-manager",
        stance=PersonaStanceType.BUILDER,
        version=version,
        content_hash=content_hash(text),
    )


def test_nothing_recorded_and_nothing_in_place_deploys() -> None:
    plan = plan_deployment(_persona(), _AGENT, None, None, None)
    assert plan is PersonaDeployActionType.DEPLOYED


def test_text_already_in_place_with_nothing_recorded_is_only_recorded() -> None:
    plan = plan_deployment(_persona(), _AGENT, None, None, content_hash("text"))
    assert plan is PersonaDeployActionType.RECORDED_ONLY


def test_same_version_and_content_in_place_changes_nothing() -> None:
    plan = plan_deployment(_persona(), _AGENT, _recorded(), _AGENT, content_hash("text"))
    assert plan is PersonaDeployActionType.UNCHANGED


def test_a_new_version_is_deployed() -> None:
    plan = plan_deployment(
        _persona("0.2.0", "better"), _AGENT, _recorded(), _AGENT, content_hash("text")
    )
    assert plan is PersonaDeployActionType.DEPLOYED


def test_an_agent_that_drifted_from_the_recorded_text_is_set_again() -> None:
    plan = plan_deployment(_persona(), _AGENT, _recorded(), _AGENT, content_hash("edited by hand"))
    assert plan is PersonaDeployActionType.DEPLOYED


def test_a_persona_moved_to_another_agent_is_deployed_there() -> None:
    plan = plan_deployment(_persona(), "agent-2", _recorded(), _AGENT, None)
    assert plan is PersonaDeployActionType.DEPLOYED


def test_changed_text_under_the_same_version_is_refused() -> None:
    with pytest.raises(PersonaRefusedError, match="raise the version"):
        plan_deployment(_persona(text="changed"), _AGENT, _recorded(), _AGENT, None)


@pytest.mark.parametrize(
    ("offered", "recorded"),
    [
        ("0.1.0", "0.2.0"),
        ("0.9.9", "0.10.0"),
        ("1.0.0-rc.1", "1.0.0"),
        ("1.0.0-alpha", "1.0.0-beta"),
    ],
)
def test_an_older_version_is_refused(offered: str, recorded: str) -> None:
    with pytest.raises(PersonaRefusedError, match="older than the recorded"):
        plan_deployment(_persona(offered), _AGENT, _recorded(recorded), _AGENT, None)


@pytest.mark.parametrize(
    ("offered", "recorded"),
    [("0.10.0", "0.9.9"), ("1.0.0", "1.0.0-rc.1"), ("1.0.0-rc.2", "1.0.0-rc.1")],
)
def test_a_newer_version_is_deployed_by_semantic_precedence(offered: str, recorded: str) -> None:
    plan = plan_deployment(_persona(offered, "n"), _AGENT, _recorded(recorded), _AGENT, None)
    assert plan is PersonaDeployActionType.DEPLOYED


_MAPPING = read_persona_agent_map(
    "agents:\n  - {role: product-manager, stance: builder, agent_id: agent-1}\n"
)


def test_a_persona_with_no_mapped_agent_is_refused_and_no_agent_is_made() -> None:
    other = _persona().model_copy(update={"stance": PersonaStanceType.CHALLENGER})
    with pytest.raises(PersonaRefusedError, match="not mapped to any Paperclip agent"):
        agent_for(other, _MAPPING)
    assert agent_for(_persona(), _MAPPING).agent_id == "agent-1"


def test_a_mapping_for_a_persona_that_is_not_there_or_a_shared_agent_is_refused() -> None:
    with pytest.raises(PersonaRefusedError, match="has no persona file"):
        check_mapping((), _MAPPING)
    twice = PersonaAgentMap.model_validate(
        {
            "agents": [
                {"role": "product-manager", "stance": "builder", "agent_id": "a"},
                {"role": "product-manager", "stance": "challenger", "agent_id": "a"},
            ]
        }
    )
    personas = (
        _persona(),
        _persona().model_copy(update={"stance": PersonaStanceType.CHALLENGER}),
    )
    with pytest.raises(PersonaRefusedError, match="more than one persona"):
        check_mapping(personas, twice)


def test_an_unreadable_mapping_is_refused() -> None:
    with pytest.raises(PersonaRefusedError, match="not readable"):
        read_persona_agent_map("agents: []\n")
