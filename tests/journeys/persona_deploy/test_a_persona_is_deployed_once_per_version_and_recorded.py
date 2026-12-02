"""Journey: Mandate sets the reviewed PM personas into two Paperclip agents' instructions, records
role, stance, version and content hash in the ledger, changes nothing on a repeat, records a new
version as a new entry, and refuses a malformed, unmapped, changed-in-place or older persona.

Runs on the journey stack: a real Postgres and the pinned (ephemeral) Paperclip. The agents are
two ordinary agents the board hired; Mandate never creates one.
"""

import hashlib
import shutil
from pathlib import Path

import httpx
import pytest

from src.business_services.roles.persona_deploy_service import (
    PersonaDeployService,
    PersonaInvalidError,
)
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.infra_services.paperclip_service import PaperclipRequestError, PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.persona_models import (
    PersonaAgentMap,
    PersonaDeployActionType,
    PersonaStanceType,
)
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.hire_a_role.support import contract_roles
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk

_REPO_PERSONAS = Path(__file__).resolve().parents[3] / "personas"
_BUILDER = "product-manager.builder.md"
_CHALLENGER = "product-manager.challenger.md"
_CONTENT_FILE = "AGENTS.md"

pytestmark = [pytest.mark.req("REQ-05"), pytest.mark.usefixtures("mandate_may_set_instructions")]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _service(postgres: PostgresService, paperclip: PaperclipService) -> PersonaDeployService:
    services = Services(postgres)
    return PersonaDeployService(postgres, services.ledger, services.repository, paperclip)


def _mapping(builder_agent: str, challenger_agent: str) -> PersonaAgentMap:
    return PersonaAgentMap.model_validate(
        {
            "agents": [
                {"role": "product-manager", "stance": "builder", "agent_id": builder_agent},
                {"role": "product-manager", "stance": "challenger", "agent_id": challenger_agent},
            ]
        }
    )


def _board_file(board: httpx.Client, agent_id: str) -> httpx.Response:
    return board.get(
        f"/api/agents/{agent_id}/instructions-bundle/file", params={"path": _CONTENT_FILE}
    )


def _board_text(board: httpx.Client, agent_id: str) -> str:
    return str(_board_file(board, agent_id).raise_for_status().json()["content"])


def _board_revision(board: httpx.Client, agent_id: str) -> str:
    return str(_board_file(board, agent_id).raise_for_status().json()["revision"]["id"])


async def _persona_entries(postgres: PostgresService) -> list[dict[str, object]]:
    async with postgres.get_session() as session:
        entries = await LedgerRepository().read_all(session)
    return [dict(e.payload) for e in entries if e.entry_type == "persona_deployment"]


def _copy_personas(target: Path) -> Path:
    target.mkdir()
    for source in _REPO_PERSONAS.glob("*.md"):
        shutil.copy(source, target / source.name)
    return target


async def test_the_reviewed_personas_are_deployed_recorded_and_not_deployed_again(
    postgres: PostgresService, paperclip: PaperclipService, desk: AgentDesk, board: httpx.Client
) -> None:
    builder_agent = desk.hire("PM builder", "deciding_role.py")
    challenger_agent = desk.hire("PM challenger", "deciding_role.py")
    mapping = _mapping(builder_agent, challenger_agent)
    service = _service(postgres, paperclip)
    roles = contract_roles()
    builder_text = (_REPO_PERSONAS / _BUILDER).read_text(encoding="utf-8")
    challenger_text = (_REPO_PERSONAS / _CHALLENGER).read_text(encoding="utf-8")

    first = await service.deploy(_REPO_PERSONAS, mapping, roles, STAMP)

    assert {r.action for r in first} == {PersonaDeployActionType.DEPLOYED}
    assert _board_text(board, builder_agent) == builder_text
    assert _board_text(board, challenger_agent) == challenger_text
    entries = await _persona_entries(postgres)
    assert [
        (e["role"], e["stance"], e["version"], e["content_hash"], e["agent_id"]) for e in entries
    ] == [
        ("product-manager", "builder", "0.1.0", _sha(builder_text), builder_agent),
        ("product-manager", "challenger", "0.1.0", _sha(challenger_text), challenger_agent),
    ]

    stamp = await service.stamp_for("product-manager", PersonaStanceType.CHALLENGER)
    assert stamp is not None
    assert (stamp.version, stamp.content_hash) == ("0.1.0", _sha(challenger_text))
    assert stamp.agent_setup == f"persona:product-manager.challenger@0.1.0#{_sha(challenger_text)}"

    revisions = (_board_revision(board, builder_agent), _board_revision(board, challenger_agent))
    again = await service.deploy(_REPO_PERSONAS, mapping, roles, STAMP)

    assert {r.action for r in again} == {PersonaDeployActionType.UNCHANGED}
    assert len(await _persona_entries(postgres)) == 2
    assert revisions == (
        _board_revision(board, builder_agent),
        _board_revision(board, challenger_agent),
    )


async def test_a_new_version_is_a_new_entry_and_an_old_or_edited_one_is_refused(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board: httpx.Client,
    tmp_path: Path,
) -> None:
    builder_agent = desk.hire("PM builder", "deciding_role.py")
    challenger_agent = desk.hire("PM challenger", "deciding_role.py")
    mapping = _mapping(builder_agent, challenger_agent)
    service = _service(postgres, paperclip)
    roles = contract_roles()
    await service.deploy(_REPO_PERSONAS, mapping, roles, STAMP)

    bumped = _copy_personas(tmp_path / "bumped")
    text = (bumped / _BUILDER).read_text(encoding="utf-8")
    new_text = text.replace("version: 0.1.0", "version: 0.2.0") + "\n- One more thing it asks.\n"
    (bumped / _BUILDER).write_text(new_text, encoding="utf-8")

    results = {r.stance: r for r in await service.deploy(bumped, mapping, roles, STAMP)}

    assert results[PersonaStanceType.BUILDER].action is PersonaDeployActionType.DEPLOYED
    assert results[PersonaStanceType.CHALLENGER].action is PersonaDeployActionType.UNCHANGED
    assert _board_text(board, builder_agent) == new_text
    entries = await _persona_entries(postgres)
    assert len(entries) == 3
    assert (entries[2]["version"], entries[2]["content_hash"]) == ("0.2.0", _sha(new_text))
    stamp = await service.stamp_for("product-manager", PersonaStanceType.BUILDER)
    assert stamp is not None and (stamp.version, stamp.content_hash) == ("0.2.0", _sha(new_text))

    edited = _copy_personas(tmp_path / "edited")
    (edited / _BUILDER).write_text(new_text + "sneaked in\n", encoding="utf-8")
    with pytest.raises(PersonaInvalidError, match="raise the version"):
        await service.deploy(edited, mapping, roles, STAMP)
    with pytest.raises(PersonaInvalidError, match="older than the recorded 0.2.0"):
        await service.deploy(_REPO_PERSONAS, mapping, roles, STAMP)

    assert _board_text(board, builder_agent) == new_text
    assert len(await _persona_entries(postgres)) == 3


async def test_a_malformed_duplicate_or_unmapped_persona_refuses_everything(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board: httpx.Client,
    tmp_path: Path,
) -> None:
    builder_agent = desk.hire("PM builder", "deciding_role.py")
    challenger_agent = desk.hire("PM challenger", "deciding_role.py")
    mapping = _mapping(builder_agent, challenger_agent)
    service = _service(postgres, paperclip)
    roles = contract_roles()

    malformed = _copy_personas(tmp_path / "malformed")
    text = (malformed / _CHALLENGER).read_text(encoding="utf-8")
    (malformed / _CHALLENGER).write_text(text.replace("stance: challenger", "stance: judge"))
    with pytest.raises(PersonaInvalidError, match="stance"):
        await service.deploy(malformed, mapping, roles, STAMP)

    unknown_role = _copy_personas(tmp_path / "unknown-role")
    text = (unknown_role / _BUILDER).read_text(encoding="utf-8")
    (unknown_role / _BUILDER).write_text(text.replace("role: product-manager", "role: wizard"))
    with pytest.raises(PersonaInvalidError, match="wizard is not a role in the delivery contract"):
        await service.deploy(unknown_role, mapping, roles, STAMP)

    duplicate = _copy_personas(tmp_path / "duplicate")
    shutil.copy(duplicate / _BUILDER, duplicate / "product-manager.builder.copy.md")
    with pytest.raises(PersonaInvalidError, match="already defined by"):
        await service.deploy(duplicate, mapping, roles, STAMP)

    only_builder = PersonaAgentMap.model_validate({"agents": [mapping.agents[0].model_dump()]})
    with pytest.raises(PersonaInvalidError, match="not mapped to any Paperclip agent"):
        await service.deploy(_REPO_PERSONAS, only_builder, roles, STAMP)

    assert await _persona_entries(postgres) == []
    for agent in (builder_agent, challenger_agent):
        assert _board_file(board, agent).status_code == 404


async def test_text_changed_in_paperclip_by_hand_is_set_back_and_recorded(
    postgres: PostgresService, paperclip: PaperclipService, desk: AgentDesk, board: httpx.Client
) -> None:
    builder_agent = desk.hire("PM builder", "deciding_role.py")
    challenger_agent = desk.hire("PM challenger", "deciding_role.py")
    mapping = _mapping(builder_agent, challenger_agent)
    service = _service(postgres, paperclip)
    roles = contract_roles()
    await service.deploy(_REPO_PERSONAS, mapping, roles, STAMP)
    board.put(
        f"/api/agents/{builder_agent}/instructions-bundle/file",
        json={
            "path": _CONTENT_FILE,
            "content": "edited by hand",
            "baseRevisionId": _board_revision(board, builder_agent),
        },
    ).raise_for_status()

    results = {r.stance: r for r in await service.deploy(_REPO_PERSONAS, mapping, roles, STAMP)}

    assert results[PersonaStanceType.BUILDER].action is PersonaDeployActionType.DEPLOYED
    assert results[PersonaStanceType.CHALLENGER].action is PersonaDeployActionType.UNCHANGED
    assert _board_text(board, builder_agent) == (_REPO_PERSONAS / _BUILDER).read_text("utf-8")
    assert len(await _persona_entries(postgres)) == 3


async def test_mandate_cannot_set_instructions_until_the_operator_allows_it(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board: httpx.Client,
    mandate_identity: MandateIdentity,
    tmp_path: Path,
) -> None:
    agent = desk.hire("PM builder", "deciding_role.py")
    board.patch(
        f"/api/agents/{mandate_identity.agent_id}/interaction-permissions",
        json={"canAssignTasksToAgents": True, "canConfigureOtherAgents": False},
    ).raise_for_status()
    mapping = PersonaAgentMap.model_validate(
        {"agents": [{"role": "product-manager", "stance": "builder", "agent_id": agent}]}
    )
    service = _service(postgres, paperclip)
    only_builder = tmp_path / "only-builder"
    only_builder.mkdir()
    shutil.copy(_REPO_PERSONAS / _BUILDER, only_builder / _BUILDER)

    with pytest.raises(PaperclipRequestError, match="canConfigureOtherAgents"):
        await service.deploy(only_builder, mapping, contract_roles(), STAMP)

    assert await _persona_entries(postgres) == []
