"""Mandate's connections, profiles and policies on 3190 (HIR-03, HIR-04): both connections
registered through the native flow and forwarding the caller's context; each agent's effective
tools are exactly its role's (default deny); every Mandate tool has an explicit gateway policy and
every GitHub write is blocked; a second run changes nothing."""

import pytest

from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.hiring_service import HiringService
from src.business_services.hiring.tool_access_service import ToolAccessService
from src.engine.hiring.tool_access_rules import forwards_context, policy_name
from src.infra_services.paperclip_service import PaperclipService
from src.models.hiring_models import ConnectionKeyType
from src.models.tool_models import MANDATE_TOOLS
from tests._helpers.live_container import live_container


@pytest.mark.req("HIR-03")
@pytest.mark.req("HIR-04")
async def test_each_agent_gets_exactly_its_roles_tools() -> None:
    async with live_container() as container:
        paperclip = container.get(PaperclipService)
        loaded = container.get(HiringManifestService).load()
        hired = await container.get(HiringService).hire_agents(loaded)
        agent_ids = {a.persona: a.agent_id for a in hired.agents}
        tools = container.get(ToolAccessService)

        report = await tools.register(loaded, agent_ids)
        mandate_id = report.connections[ConnectionKeyType.MANDATE]
        github_id = report.connections[ConnectionKeyType.GITHUB_READ]
        for connection_id in (mandate_id, github_id):
            assert forwards_context((await paperclip.connection(connection_id)).config)

        github_catalog = await paperclip.connection_catalog(github_id)
        reads = {e.tool_name for e in github_catalog if e.status == "active"}
        assert reads and not any(e.is_write for e in github_catalog if e.status == "active")
        for persona, spec in loaded.manifest.personas.items():
            effective = await paperclip.effective_tools(agent_ids[persona])
            mandate = {
                t.tool_name for t in effective.allowed_tools if t.connection_id == mandate_id
            }
            github = {t.tool_name for t in effective.allowed_tools if t.connection_id == github_id}
            others = {t.connection_id for t in effective.allowed_tools} - {mandate_id, github_id}
            assert mandate == set(spec.tools.mandate), persona
            assert github == (reads if spec.tools.github_reads else set()), persona
            assert not others, persona

        names = {p.name: p for p in await paperclip.tool_policies()}
        label = tools.label
        for tool in MANDATE_TOOLS:
            policy = names[policy_name(label, f"{tool.name} {tool.gateway_policy.value}")]
            assert policy.policy_type == tool.gateway_policy.value
        block = names[policy_name(label, "GitHub read-only, every write blocked")]
        assert block.policy_type == "block" and block.selectors == {"connectionId": github_id}

        again = await tools.register(loaded, agent_ids)
        assert again.changes == ()
