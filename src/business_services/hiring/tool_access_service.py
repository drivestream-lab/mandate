"""Registers Mandate's two connections and gives each agent exactly its role's tools (HIR-03,
HIR-04, ADR-004): each connection through the native connect and finish flow, forwarding the
caller's context; a profile per persona and connection, default deny, bound to its agent, with the
connection installed only for the agents that use it; an explicit gateway policy for every Mandate
tool, and a block on every write through the GitHub connection. Run again, it puts back whatever
differs and changes nothing else."""

import hashlib

from injector import inject
from pydantic import JsonValue

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.hiring.hire_stamp import hire_stamp
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.mcp_settings import McpSettings
from src.configs.programme_settings import ProgrammeSettings
from src.engine.hiring.tool_access_rules import (
    ACTIVE,
    connection_link,
    connection_name,
    forwarding_config,
    forwards_context,
    policy_name,
    profile_key,
    uses_connection,
    wanted_entry_ids,
)
from src.engine.ledger.idempotency_key import idempotency_key
from src.infra_services.paperclip_service import PaperclipError, PaperclipService
from src.models.hiring_models import ConnectionKeyType, LoadedManifest, ToolAccessReport
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType
from src.models.paperclip_models import CatalogEntry, ToolPolicy, ToolProfile
from src.models.tool_models import MANDATE_TOOLS

_ARCHIVED = "archived"
_AGENT = "agent"
_POLICY_PRIORITY = 10


class ToolAccessRefusedError(PaperclipError):
    """The connections cannot be set up; the message names the cause."""


class ToolAccessService(BaseBusinessService):
    @inject
    def __init__(self, paperclip: PaperclipService, ledger: LedgerService) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._ledger = ledger
        self._mcp = McpSettings.get_instance()
        self._programme = ProgrammeSettings.get_instance().name

    @property
    def label(self) -> str:
        return self._mcp.connection_label

    async def register(self, loaded: LoadedManifest, agent_ids: dict[str, str]) -> ToolAccessReport:
        base_url = self._mcp.gateway_base_url
        if not base_url:
            raise ToolAccessRefusedError("MCP_GATEWAY_BASE_URL is not set for this deployment")
        changes: list[str] = []
        connections: dict[ConnectionKeyType, str] = {}
        profiles = await self._paperclip.tool_profiles()
        policies = await self._paperclip.tool_policies()
        for key in ConnectionKeyType:
            connection_id = await self._connection(key, connection_link(key, base_url), changes)
            connections[key] = connection_id
            await self._paperclip.refresh_catalog(connection_id)
            catalog = await self._paperclip.connection_catalog(connection_id)
            await self._policies(key, connection_id, catalog, policies, changes)
            users: list[str] = []
            for persona, spec in sorted(loaded.manifest.personas.items()):
                if not uses_connection(spec.tools, key):
                    continue
                agent_id = agent_ids[persona]
                users.append(agent_id)
                wanted = wanted_entry_ids(spec.tools, key, catalog)
                await self._profile(
                    key, persona, agent_id, connection_id, wanted, profiles, changes
                )
            installs = await self._paperclip.connection_installs(connection_id)
            held = sorted(i.target_id for i in installs if i.target_type == _AGENT)
            if held != sorted(users) or any(i.target_type != _AGENT for i in installs):
                await self._paperclip.put_agent_installs(connection_id, users)
                changes.append(f"{key.value}: installs for {len(users)} agents")
        report = ToolAccessReport(connections=connections, changes=tuple(changes))
        if changes:
            await self._record(loaded, report)
        return report

    async def _connection(self, key: ConnectionKeyType, link: str, changes: list[str]) -> str:
        name = connection_name(key, self.label)
        found = [
            c
            for c in await self._paperclip.connections()
            if c.name == name and c.status != _ARCHIVED
        ]
        if len(found) > 1:
            raise ToolAccessRefusedError(f"{len(found)} connections are named {name}")
        if found:
            connection = await self._paperclip.connection(found[0].id)
        else:
            token = self._mcp.connector_token().get_secret_value()
            connected = await self._paperclip.connect_app(link, name, token)
            await self._paperclip.finish_app(
                connected.connection_id,
                [e.id for e in connected.catalog if e.status == ACTIVE],
            )
            changes.append(f"{key.value}: connected")
            connection = await self._paperclip.connection(connected.connection_id)
        config = dict(connection.config)
        if config.get("url") != link:
            raise ToolAccessRefusedError(
                f"{name} points at {config.get('url')}, not {link}: archive it and hire again"
            )
        if not forwards_context(config):
            await self._paperclip.update_connection_config(connection.id, forwarding_config(config))
            if not forwards_context((await self._paperclip.connection(connection.id)).config):
                raise ToolAccessRefusedError(f"{name} does not hold the forwarded context")
            changes.append(f"{key.value}: caller context forwarded")
        return connection.id

    async def _policies(
        self,
        key: ConnectionKeyType,
        connection_id: str,
        catalog: list[CatalogEntry],
        policies: list[ToolPolicy],
        changes: list[str],
    ) -> None:
        wanted: list[tuple[str, dict[str, JsonValue]]] = []
        if key is ConnectionKeyType.MANDATE:
            by_name = {e.tool_name: e for e in catalog if e.status == ACTIVE}
            for tool in MANDATE_TOOLS:
                entry = by_name.get(tool.name)
                if entry is None:
                    continue
                wanted.append(
                    (
                        policy_name(self.label, f"{tool.name} {tool.gateway_policy.value}"),
                        {
                            "policyType": tool.gateway_policy.value,
                            "selectors": {"catalogEntryId": entry.id},
                            "conditions": None,
                        },
                    )
                )
        else:
            wanted.append(
                (
                    policy_name(self.label, "GitHub read-only, every write blocked"),
                    {
                        "policyType": "block",
                        "selectors": {"connectionId": connection_id},
                        "conditions": {"risk": {"isWrite": True}},
                    },
                )
            )
        for name, body in wanted:
            found = [p for p in policies if p.name == name]
            if not found:
                created = await self._paperclip.create_policy(
                    {"name": name, "priority": _POLICY_PRIORITY, "enabled": True, **body}
                )
                policies.append(created)
                changes.append(f"policy set: {name}")
                continue
            policy = found[0]
            if (
                policy.policy_type != body["policyType"]
                or policy.selectors != body["selectors"]
                or policy.conditions != body["conditions"]
                or not policy.enabled
            ):
                await self._paperclip.update_policy(policy.id, {**body, "enabled": True})
                changes.append(f"policy put back: {name}")

    async def _profile(
        self,
        key: ConnectionKeyType,
        persona: str,
        agent_id: str,
        connection_id: str,
        wanted: frozenset[str],
        profiles: list[ToolProfile],
        changes: list[str],
    ) -> None:
        profile_key_ = profile_key(self.label, key, persona)
        entries: list[JsonValue] = [
            {
                "selectorType": "catalog_entry",
                "effect": "include",
                "connectionId": connection_id,
                "catalogEntryId": entry_id,
            }
            for entry_id in sorted(wanted)
        ]
        found = [p for p in profiles if p.profile_key == profile_key_]
        if not found:
            profile = await self._paperclip.create_profile(
                {
                    "profileKey": profile_key_,
                    "name": f"Mandate ({self.label}): {persona} on {key.value}",
                    "defaultAction": "deny",
                    "entries": entries,
                }
            )
            profiles.append(profile)
            changes.append(f"profile created: {profile_key_}")
        else:
            profile = found[0]
            held = {e.catalog_entry_id for e in profile.entries if e.effect == "include"}
            if (
                held != set(wanted)
                or any(
                    e.effect != "include" or e.selector_type != "catalog_entry"
                    for e in profile.entries
                )
                or profile.default_action != "deny"
                or profile.status != ACTIVE
            ):
                await self._paperclip.update_profile(
                    profile.id, {"entries": entries, "defaultAction": "deny", "status": ACTIVE}
                )
                changes.append(f"profile put back: {profile_key_}")
        bound = {(b.target_type, b.target_id) for b in profile.bindings}
        if (_AGENT, agent_id) not in bound:
            await self._paperclip.bind_profile(profile.id, agent_id)
            changes.append(f"profile bound: {profile_key_}")
        for target_type, target_id in sorted(bound - {(_AGENT, agent_id)}):
            await self._paperclip.unbind_profile(profile.id, target_type, target_id)
            changes.append(f"profile unbound from {target_type} {target_id}: {profile_key_}")

    async def _record(self, loaded: LoadedManifest, report: ToolAccessReport) -> None:
        digest = hashlib.sha256("\n".join(report.changes).encode()).hexdigest()[:12]
        await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(
                    self._programme,
                    None,
                    None,
                    1,
                    f"tool-access-{loaded.manifest_hash[:16]}-{digest}",
                ),
                entry_type=LedgerEntryType.TOOL_ACCESS_SET,
                programme=self._programme,
                actor="mandate",
                version_stamp=hire_stamp(loaded.manifest_hash),
                payload={
                    "connections": {k.value: v for k, v in report.connections.items()},
                    "changes": list[JsonValue](report.changes),
                },
            )
        )
