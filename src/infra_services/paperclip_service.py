"""PaperclipService: Mandate's native REST client for the pinned Paperclip build (ADR-002, ADR-006).

Mandate acts with its board key in its one configured company. On start it reads the server's
build and stops unless it is the pinned commit, and it reads the company, so a wrong id stops too.
Every read parses into a typed model; a response that does not parse stops with its path.
"""

from collections.abc import Mapping
from typing import Final

import httpx
from injector import inject
from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError

from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT, PaperclipSettings
from src.infra_services.base_infra_service import BaseInfraService
from src.models.paperclip_models import (
    ActionRequest,
    ActivePauseHold,
    Agent,
    AgentRun,
    AgentSkills,
    AiConnection,
    CatalogEntry,
    CompanySkill,
    ConnectResult,
    EffectiveTools,
    InteractionPermissions,
    Approval,
    Comment,
    Company,
    InstructionsBundle,
    InstructionsFile,
    Issue,
    IssueDraft,
    IssueStatusType,
    ServerHealth,
    ToolConnection,
    ToolInstall,
    ToolPolicy,
    ToolProfile,
    TreeControlModeType,
    TreeHold,
    TreeControlState,
    TreeHoldResult,
    TrustRule,
    RunEvent,
    Watchdog,
)

_PAGE_SIZE: Final = 100

type QueryParams = Mapping[str, str | int]
type JsonBody = Mapping[str, JsonValue]


class PaperclipError(RuntimeError):
    """A Paperclip call failed or answered in a shape Mandate does not know."""


class UnknownPaperclipBuildError(PaperclipError):
    """The server is not the pinned build; Mandate does not run on it."""


class PaperclipRequestError(PaperclipError):
    def __init__(self, method: str, path: str, status_code: int, detail: str) -> None:
        super().__init__(f"{method} {path} answered {status_code}: {detail[:300]}")
        self.status_code = status_code


class PaperclipNotOpenError(PaperclipError):
    """A call was made before initialize()."""


class PaperclipService(BaseInfraService):
    @inject
    def __init__(self) -> None:
        self._settings = PaperclipSettings.get_instance()
        self._client: httpx.AsyncClient | None = None

    @property
    def company_id(self) -> str:
        return self._settings.company_id

    async def initialize(self) -> None:
        self._client = httpx.AsyncClient(
            base_url=self._settings.base_url(),
            headers={"Authorization": f"Bearer {self._settings.board_key().get_secret_value()}"},
            timeout=self._settings.request_timeout_seconds,
        )
        await self.require_pinned_build()
        await self.company()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def health_check(self) -> bool:
        try:
            await self.require_pinned_build()
        except (PaperclipError, httpx.HTTPError):
            return False
        return True

    async def require_pinned_build(self) -> ServerHealth:
        health = await self._get(ServerHealth, "/health")
        if health.commit != PINNED_PAPERCLIP_COMMIT:
            raise UnknownPaperclipBuildError(
                f"Paperclip build {health.commit} is not the pinned {PINNED_PAPERCLIP_COMMIT}"
            )
        return health

    # Company and agents

    async def company(self) -> Company:
        return await self._get(Company, f"/companies/{self.company_id}")

    async def agents(self) -> list[Agent]:
        return await self._get(list[Agent], f"/companies/{self.company_id}/agents")

    async def agent(self, agent_id: str) -> Agent:
        return await self._get(Agent, f"/agents/{agent_id}")

    async def create_agent(self, body: JsonBody) -> Agent:
        """A direct hire by the board (the company does not require hire approvals)."""
        return await self._send(Agent, "POST", f"/companies/{self.company_id}/agents", body)

    async def update_agent(self, agent_id: str, body: JsonBody) -> Agent:
        return await self._send(Agent, "PATCH", f"/agents/{agent_id}", body)

    async def terminate_agent(self, agent_id: str) -> None:
        await self._request("POST", f"/agents/{agent_id}/terminate", body={})

    async def set_agent_permissions(
        self, agent_id: str, can_assign_tasks: bool, can_create_agents: bool
    ) -> None:
        await self._request(
            "PATCH",
            f"/agents/{agent_id}/permissions",
            body={
                "canAssignTasks": can_assign_tasks,
                "canCreateAgents": can_create_agents,
                "canCreateSkills": False,
            },
        )

    async def interaction_permissions(self, agent_id: str) -> InteractionPermissions:
        return await self._get(
            InteractionPermissions, f"/agents/{agent_id}/interaction-permissions"
        )

    async def set_interaction_permissions(
        self, agent_id: str, can_assign_tasks_to_agents: bool
    ) -> None:
        await self._request(
            "PATCH",
            f"/agents/{agent_id}/interaction-permissions",
            body={
                "canAssignTasksToAgents": can_assign_tasks_to_agents,
                "canConfigureOtherAgents": False,
            },
        )

    async def ai_connections(self) -> list[AiConnection]:
        return await self._get_listed(
            AiConnection, f"/companies/{self.company_id}/ai-connections", "connections"
        )

    # Skills

    async def company_skills(self) -> list[CompanySkill]:
        return await self._get(list[CompanySkill], f"/companies/{self.company_id}/skills")

    async def import_skills(self, source: str) -> None:
        await self._request(
            "POST", f"/companies/{self.company_id}/skills/import", body={"source": source}
        )

    async def agent_skills(self, agent_id: str) -> AgentSkills:
        return await self._get(AgentSkills, f"/agents/{agent_id}/skills")

    async def sync_agent_skills(self, agent_id: str, keys: list[str]) -> None:
        """Replace the agent's desired skills with exactly these keys."""
        await self._request(
            "POST",
            f"/agents/{agent_id}/skills/sync",
            body={"mode": "replace", "desiredSkills": list[JsonValue](keys)},
        )

    async def issue_runs(self, issue_id: str) -> list[AgentRun]:
        return await self._get(list[AgentRun], f"/issues/{issue_id}/runs")

    async def run_events(self, run_id: str) -> list[RunEvent]:
        return await self._get(list[RunEvent], f"/heartbeat-runs/{run_id}/events")

    # Issues and the tree

    async def create_issue(self, draft: IssueDraft) -> Issue:
        return await self._send(
            Issue, "POST", f"/companies/{self.company_id}/issues", self._draft_body(draft)
        )

    async def create_child_issue(self, parent_id: str, draft: IssueDraft) -> Issue:
        return await self._send(
            Issue, "POST", f"/issues/{parent_id}/children", self._draft_body(draft)
        )

    async def child_titled(self, parent_id: str, draft: IssueDraft) -> Issue:
        """The parent's child with the draft's title, created from the draft if there is none:
        the title is the child's idempotency key (ER-01)."""
        for child in await self.children(parent_id):
            if child.title == draft.title:
                return child
        return await self.create_child_issue(parent_id, draft)

    async def update_issue_description(self, issue_id: str, description: str) -> Issue:
        return await self._send(Issue, "PATCH", f"/issues/{issue_id}", {"description": description})

    async def issue(self, issue_id: str) -> Issue:
        return await self._get(Issue, f"/issues/{issue_id}")

    async def set_issue_status(self, issue_id: str, status: IssueStatusType) -> Issue:
        return await self._send(Issue, "PATCH", f"/issues/{issue_id}", {"status": status.value})

    async def set_issue_status_with_comment(
        self, issue_id: str, status: IssueStatusType, comment: str
    ) -> Issue:
        """One change: the status and the comment that says why, in Paperclip's one transaction."""
        body: JsonBody = {"status": status.value, "comment": comment}
        return await self._send(Issue, "PATCH", f"/issues/{issue_id}", body)

    async def assign_issue(self, issue_id: str, agent_id: str, description: str) -> Issue:
        """Give a resting issue its brief and its assignee, and set it to todo (which wakes it)."""
        body: JsonBody = {
            "description": description,
            "assigneeAgentId": agent_id,
            "status": IssueStatusType.TODO.value,
        }
        return await self._send(Issue, "PATCH", f"/issues/{issue_id}", body)

    async def children(self, parent_id: str) -> list[Issue]:
        return await self._issues({"parentId": parent_id})

    async def descendants(self, root_id: str) -> list[Issue]:
        return await self._issues({"descendantOf": root_id})

    async def comments(self, issue_id: str) -> list[Comment]:
        return await self._get(list[Comment], f"/issues/{issue_id}/comments")

    async def add_comment(self, issue_id: str, body: str) -> Comment:
        return await self._send(Comment, "POST", f"/issues/{issue_id}/comments", {"body": body})

    # Watchdogs

    async def watchdog(self, issue_id: str) -> Watchdog | None:
        path = f"/issues/{issue_id}/watchdog"
        response = await self._request("GET", path)
        if response.content.strip() in (b"", b"null"):
            return None
        return self._parse(Watchdog, "GET", path, response)

    async def set_watchdog(self, issue_id: str, agent_id: str, instructions: str) -> Watchdog:
        return await self._send(
            Watchdog,
            "PUT",
            f"/issues/{issue_id}/watchdog",
            {"agentId": agent_id, "instructions": instructions},
        )

    async def remove_watchdog(self, issue_id: str) -> None:
        await self._request("DELETE", f"/issues/{issue_id}/watchdog")

    # Tree holds

    async def tree_holds(self, root_id: str) -> list[TreeHold]:
        return await self._get(list[TreeHold], f"/issues/{root_id}/tree-holds")

    async def hold_tree(self, root_id: str, mode: TreeControlModeType, reason: str) -> TreeHold:
        result = await self._send(
            TreeHoldResult,
            "POST",
            f"/issues/{root_id}/tree-holds",
            {"mode": mode.value, "reason": reason},
        )
        return result.hold

    async def release_tree_hold(self, root_id: str, hold_id: str, reason: str) -> TreeHold:
        return await self._send(
            TreeHold, "POST", f"/issues/{root_id}/tree-holds/{hold_id}/release", {"reason": reason}
        )

    async def active_pause_hold(self, issue_id: str) -> ActivePauseHold | None:
        """The pause hold in force over the issue (from it or an ancestor), if any."""
        state = await self._get(TreeControlState, f"/issues/{issue_id}/tree-control/state")
        return state.active_pause_hold

    async def has_active_run(self, issue_id: str) -> bool:
        """Whether an agent run is working the issue now."""
        response = await self._request("GET", f"/issues/{issue_id}/active-run")
        return response.content.strip() not in (b"", b"null")

    # Instruction bundles

    async def instructions_bundle(self, agent_id: str) -> InstructionsBundle:
        return await self._get(InstructionsBundle, f"/agents/{agent_id}/instructions-bundle")

    async def instructions_file(self, agent_id: str, path: str) -> InstructionsFile:
        return await self._get(
            InstructionsFile, f"/agents/{agent_id}/instructions-bundle/file", {"path": path}
        )

    async def write_instructions_file(
        self, agent_id: str, path: str, content: str, base_hash: str
    ) -> InstructionsFile:
        """Write one file only if it still has base_hash; Paperclip refuses a stale write."""
        return await self._send(
            InstructionsFile,
            "PUT",
            f"/agents/{agent_id}/instructions-bundle/file",
            {"path": path, "content": content, "baseHash": base_hash},
        )

    # Tools: connections, installs, profiles, trust rules

    async def connections(self) -> list[ToolConnection]:
        return await self._get_listed(
            ToolConnection, f"/companies/{self.company_id}/tools/connections", "connections"
        )

    async def connection_installs(self, connection_id: str) -> list[ToolInstall]:
        return await self._get_listed(
            ToolInstall, f"/tool-connections/{connection_id}/installs", "installs"
        )

    async def tool_profiles(self) -> list[ToolProfile]:
        return await self._get_listed(
            ToolProfile, f"/companies/{self.company_id}/tools/profiles", "profiles"
        )

    async def effective_profiles(self, agent_id: str) -> list[ToolProfile]:
        return await self._get_listed(
            ToolProfile,
            f"/companies/{self.company_id}/tools/profiles/effective/agents/{agent_id}",
            "profiles",
        )

    async def effective_tools(self, agent_id: str) -> EffectiveTools:
        return await self._get(
            EffectiveTools,
            f"/companies/{self.company_id}/tools/profiles/effective/agents/{agent_id}",
        )

    async def connect_app(self, link: str, name: str, bearer_token: str) -> ConnectResult:
        """Register a remote MCP server by its link, with its bearer token kept by Paperclip."""
        return await self._send(
            ConnectResult,
            "POST",
            f"/companies/{self.company_id}/tools/apps/connect",
            {
                "link": link,
                "name": name,
                "authMode": "bearer",
                "credentialValues": {"credentials.authorization": bearer_token},
            },
        )

    async def finish_app(self, connection_id: str, enabled_entry_ids: list[str]) -> None:
        """Finish the connection with its tools enabled and no agent given access yet."""
        await self._request(
            "POST",
            f"/companies/{self.company_id}/tools/apps/{connection_id}/finish",
            body={
                "enabledCatalogEntryIds": list[JsonValue](enabled_entry_ids),
                "askFirstCatalogEntryIds": [],
                "access": {"agentIds": []},
            },
        )

    async def connection(self, connection_id: str) -> ToolConnection:
        return await self._get(ToolConnection, f"/tool-connections/{connection_id}")

    async def update_connection_config(
        self, connection_id: str, config: dict[str, JsonValue]
    ) -> None:
        await self._request("PATCH", f"/tool-connections/{connection_id}", body={"config": config})

    async def connection_catalog(self, connection_id: str) -> list[CatalogEntry]:
        return await self._get_listed(
            CatalogEntry, f"/tool-connections/{connection_id}/catalog", "catalog"
        )

    async def refresh_catalog(self, connection_id: str) -> None:
        await self._request("POST", f"/tool-connections/{connection_id}/catalog/refresh", body={})

    async def put_agent_installs(self, connection_id: str, agent_ids: list[str]) -> None:
        """The connection installed for exactly these agents."""
        installs: list[JsonValue] = [
            {"targetType": "agent", "targetId": agent_id} for agent_id in sorted(agent_ids)
        ]
        await self._request(
            "PUT", f"/tool-connections/{connection_id}/installs", body={"installs": installs}
        )

    async def tool_policies(self) -> list[ToolPolicy]:
        return await self._get_listed(
            ToolPolicy, f"/companies/{self.company_id}/tools/policies", "policies"
        )

    async def create_policy(self, body: JsonBody) -> ToolPolicy:
        return await self._send(
            ToolPolicy, "POST", f"/companies/{self.company_id}/tools/policies", body
        )

    async def delete_policy(self, policy_id: str) -> None:
        await self._request("DELETE", f"/companies/{self.company_id}/tools/policies/{policy_id}")

    async def update_policy(self, policy_id: str, body: JsonBody) -> None:
        await self._request(
            "PATCH", f"/companies/{self.company_id}/tools/policies/{policy_id}", body=body
        )

    async def create_profile(self, body: JsonBody) -> ToolProfile:
        return await self._send(
            ToolProfile, "POST", f"/companies/{self.company_id}/tools/profiles", body
        )

    async def update_profile(self, profile_id: str, body: JsonBody) -> None:
        await self._request("PATCH", f"/tool-profiles/{profile_id}", body=body)

    async def delete_profile(self, profile_id: str) -> None:
        """Delete a tool profile, with any binding it still has (force)."""
        await self._request("DELETE", f"/tool-profiles/{profile_id}", body={"force": True})

    async def bind_profile(self, profile_id: str, agent_id: str) -> None:
        await self._request(
            "POST",
            f"/companies/{self.company_id}/tools/profiles/{profile_id}/bind",
            body={"targetType": "agent", "targetId": agent_id, "priority": 100},
        )

    async def unbind_profile(self, profile_id: str, target_type: str, target_id: str) -> None:
        await self._request(
            "POST",
            f"/companies/{self.company_id}/tools/profiles/{profile_id}/unbind",
            body={"targetType": target_type, "targetId": target_id},
        )

    async def trust_rules(self) -> list[TrustRule]:
        return await self._get_listed(
            TrustRule, f"/companies/{self.company_id}/tools/trust-rules", "trustRules"
        )

    # Approval state

    async def approvals(self) -> list[Approval]:
        return await self._get(list[Approval], f"/companies/{self.company_id}/approvals")

    async def approval(self, approval_id: str) -> Approval:
        return await self._get(Approval, f"/approvals/{approval_id}")

    async def action_requests(self) -> list[ActionRequest]:
        return await self._get_listed(
            ActionRequest, f"/companies/{self.company_id}/tools/action-requests", "actionRequests"
        )

    # Transport

    @staticmethod
    def _draft_body(draft: IssueDraft) -> dict[str, str | bool | None]:
        body: dict[str, str | bool | None] = draft.model_dump(
            by_alias=True, mode="json", exclude_none=True
        )
        return body

    async def _issues(self, params: QueryParams) -> list[Issue]:
        found: list[Issue] = []
        offset = 0
        while True:
            page = await self._get(
                list[Issue],
                f"/companies/{self.company_id}/issues",
                {**params, "limit": _PAGE_SIZE, "offset": offset},
            )
            found.extend(page)
            if len(page) < _PAGE_SIZE:
                return found
            offset += _PAGE_SIZE

    async def _get_listed[M: BaseModel](self, model: type[M], path: str, key: str) -> list[M]:
        response = await self._request("GET", path)
        try:
            wrapped = TypeAdapter(dict[str, JsonValue]).validate_json(response.content)
            if key not in wrapped:
                raise PaperclipError(f"GET {path} answered without {key}")
            return TypeAdapter(list[model]).validate_python(wrapped[key])
        except ValidationError as error:
            raise PaperclipError(f"GET {path} answered an unknown shape: {error}") from error

    async def _get[T](self, shape: type[T], path: str, params: QueryParams | None = None) -> T:
        response = await self._request("GET", path, params=params)
        return self._parse(shape, "GET", path, response)

    async def _send[T](self, shape: type[T], method: str, path: str, body: JsonBody) -> T:
        response = await self._request(method, path, body=body)
        return self._parse(shape, method, path, response)

    async def _request(
        self,
        method: str,
        path: str,
        params: QueryParams | None = None,
        body: JsonBody | None = None,
    ) -> httpx.Response:
        if self._client is None:
            raise PaperclipNotOpenError("PaperclipService is not open")
        response = await self._client.request(method, path, params=params, json=body)
        if response.is_error:
            raise PaperclipRequestError(method, path, response.status_code, response.text)
        return response

    @staticmethod
    def _parse[T](shape: type[T], method: str, path: str, response: httpx.Response) -> T:
        try:
            return TypeAdapter(shape).validate_json(response.content or b"null")
        except ValidationError as error:
            raise PaperclipError(f"{method} {path} answered an unknown shape: {error}") from error
