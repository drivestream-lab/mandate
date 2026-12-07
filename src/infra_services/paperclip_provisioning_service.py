"""Mandate's client for Paperclip's board API, as the provisioner.

Only the onboarding job uses it, to set up a programme's fleet in its company: read the
provisioner's own grants, close the skill policy, import the pinned skills, create agents (paused),
set their persona, skills and least rights, test the runtime, mint the coordinator's key and
resume. It reads every change back through the caller. The key is read from a file by path and is
never logged; an error names the status and the path, never a header or a body that could hold a
secret. It sets or reads no AI connection. The lane uses it to recover an agent whose run failed:
clear its error, or reset its session for one task.
"""

import json
from pathlib import Path
from typing import TypeVar

import httpx
from injector import NoInject, inject
from pydantic import BaseModel, ConfigDict, JsonValue, TypeAdapter, ValidationError

from src.configs.fleet_settings import FleetSettings
from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT
from src.infra_services.base_infra_service import BaseInfraService
from src.infra_services.paperclip_service import PaperclipError, check_release
from src.logging import get_logger
from src.models.paperclip_models import PaperclipHealth, SkillPolicy
from src.models.provisioning_models import (
    BudgetPolicyRequest,
    CreateDeskProjectRequest,
    DeskProject,
    DeskWorkspaceRequest,
    AdapterTestReport,
    AdapterTestRequest,
    AgentDetail,
    AiAccountList,
    AgentFlagsRequest,
    AgentKeyRecord,
    AgentSkillReport,
    CompanySkill,
    CreateAgentRequest,
    CreatedAgent,
    GrantChangeRequest,
    InstructionsFile,
    InstructionsWrite,
    InteractionFlagsRequest,
    InteractionReport,
    KeyRequest,
    MemberList,
    SecretProviderReport,
    SkillFile,
    SkillImportRequest,
    SkillImportResult,
    SkillPolicyRequest,
    SkillSyncRequest,
    UpdateAgentRequest,
    WhoAmI,
)

logger = get_logger()
_JSON = {"Content-Type": "application/json"}
_MAX_ERROR_TEXT = 200
M = TypeVar("M", bound=BaseModel)
_OBJECT = TypeAdapter(dict[str, JsonValue])
_SKILLS = TypeAdapter(list[CompanySkill])
_RULES = TypeAdapter(list[dict[str, JsonValue]])
_DESK_PROJECTS = TypeAdapter(tuple[DeskProject, ...])


class ProvisioningError(PaperclipError):
    """Paperclip refused a provisioning call, or answered something Mandate cannot read."""

    def __init__(self, status_code: int, path: str, detail: str) -> None:
        super().__init__(f"Paperclip answered {status_code} for {path}: {detail}")
        self.status_code = status_code
        self.path = path


class PaperclipProvisioningService(BaseInfraService):
    """The provisioner's calls to one Paperclip."""

    @inject
    def __init__(
        self,
        settings: NoInject[FleetSettings | None] = None,
        *,
        pinned_commit: NoInject[str] = PINNED_PAPERCLIP_COMMIT,
    ) -> None:
        self._settings = settings if settings is not None else FleetSettings.get_instance()
        self._pinned_commit = pinned_commit
        self._client: httpx.AsyncClient | None = None

    async def initialize(self) -> None:
        """Read the provisioner's key, open the connection and refuse an unrecognised release."""
        if self._client is not None:
            return
        key = Path(self._settings.provisioner_key_file).expanduser().read_text(encoding="utf-8")
        client = httpx.AsyncClient(
            base_url=self._settings.paperclip_base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {key.strip()}"},
            timeout=self._settings.request_timeout_seconds,
        )
        try:
            response = await client.get("/api/health")
            response.raise_for_status()
            check_release(
                PaperclipHealth.model_validate_json(response.content), self._pinned_commit
            )
        except BaseException:
            await client.aclose()
            raise
        self._client = client

    @property
    def is_initialised(self) -> bool:
        return self._client is not None

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def health_check(self) -> bool:
        try:
            self._ready()
            return True
        except PaperclipError:
            return False

    async def whoami(self) -> WhoAmI:
        return await self._get_as(WhoAmI, "/api/cli-auth/me")

    async def members(self, company_id: str) -> MemberList:
        return await self._get_as(MemberList, f"/api/companies/{company_id}/members")

    async def secret_providers(self, company_id: str) -> SecretProviderReport:
        return await self._get_as(
            SecretProviderReport, f"/api/companies/{company_id}/secret-providers/health"
        )

    async def skill_policy(
        self, company_id: str
    ) -> tuple[SkillPolicy, tuple[dict[str, JsonValue], ...]]:
        """The policy, and its rules exactly as Paperclip holds them, so a write keeps them."""
        path = f"/api/companies/{company_id}/skill-policy"
        raw = await self._json(await self._send("GET", path))
        try:
            rules = tuple(_RULES.validate_python(raw.get("rules", [])))
        except ValidationError as error:
            raise ProvisioningError(200, path, "the rules are not readable") from error
        return self._validate(SkillPolicy, raw, path), rules

    async def set_budget_policy(self, company_id: str, request: BudgetPolicyRequest) -> None:
        await self._send(
            "POST", f"/api/companies/{company_id}/budgets/policies", content=request.to_json()
        )

    async def put_skill_policy(self, company_id: str, request: SkillPolicyRequest) -> None:
        await self._send(
            "PUT", f"/api/companies/{company_id}/skill-policy", content=request.to_json()
        )

    async def company_skills(self, company_id: str) -> tuple[CompanySkill, ...]:
        path = f"/api/companies/{company_id}/skills"
        response = await self._send("GET", path)
        try:
            body: JsonValue = response.json()
            if isinstance(body, dict):
                body = body.get("skills", [])
            return tuple(_SKILLS.validate_python(body))
        except (ValueError, ValidationError) as error:
            raise ProvisioningError(
                response.status_code, path, "the skills are not readable"
            ) from error

    async def import_skills(self, company_id: str, source: str) -> SkillImportResult:
        path = f"/api/companies/{company_id}/skills/import"
        response = await self._send(
            "POST", path, content=SkillImportRequest(source=source).to_json()
        )
        return self._validate(SkillImportResult, await self._json(response), path)

    async def skill_file(self, company_id: str, skill_id: str, file_path: str) -> SkillFile:
        path = f"/api/companies/{company_id}/skills/{skill_id}/files"
        response = await self._send("GET", path, params={"path": file_path})
        return self._validate(SkillFile, await self._json(response), path)

    async def agent(self, agent_id: str) -> AgentDetail | None:
        """The agent, or None when Paperclip has none with this id."""
        path = f"/api/agents/{agent_id}"
        response = await self._send("GET", path, allow={404})
        if response.status_code == 404:
            return None
        return self._validate(AgentDetail, await self._json(response), path)

    async def interactions(self, agent_id: str) -> InteractionReport:
        return await self._get_as(
            InteractionReport, f"/api/agents/{agent_id}/interaction-permissions"
        )

    async def agent_skills(self, agent_id: str) -> AgentSkillReport:
        return await self._get_as(AgentSkillReport, f"/api/agents/{agent_id}/skills")

    async def create_agent(self, company_id: str, request: CreateAgentRequest) -> CreatedAgent:
        path = f"/api/companies/{company_id}/agents"
        response = await self._send("POST", path, content=request.to_json())
        return self._validate(CreatedAgent, await self._json(response), path)

    async def finish_setup(self, company_id: str, request: CreateAgentRequest) -> None:
        await self._send(
            "POST", f"/api/companies/{company_id}/agent-hires", content=request.to_json()
        )

    async def update_agent(self, agent_id: str, request: UpdateAgentRequest) -> None:
        """Put an agent's name, runtime, config or runtime config back, in place (never deleted)."""
        await self._send("PATCH", f"/api/agents/{agent_id}", content=request.to_json())

    async def sync_skills(
        self, agent_id: str, keys: tuple[str, ...], mode: str = "replace"
    ) -> None:
        """Replace the agent's desired skills with these, or (mode `remove`) take these away."""
        await self._send(
            "POST",
            f"/api/agents/{agent_id}/skills/sync",
            content=SkillSyncRequest(mode=mode, desired_skills=keys).to_json(),
        )

    async def ai_accounts(self, company_id: str) -> AiAccountList:
        """The company's AI accounts as the board key sees them. Ids and labels only."""
        return await self._get_as(AiAccountList, f"/api/companies/{company_id}/ai-connections")

    async def pause(self, agent_id: str) -> None:
        await self._send("POST", f"/api/agents/{agent_id}/pause", content="{}")

    async def resume(self, agent_id: str) -> None:
        await self._send("POST", f"/api/agents/{agent_id}/resume", content="{}")

    async def agent_status(self, agent_id: str) -> str | None:
        """The agent's status as Paperclip reports it (idle, running, error, paused...)."""
        detail = await self.agent(agent_id)
        return None if detail is None else detail.status

    async def clear_error(self, agent_id: str) -> None:
        """Put an agent that ended in error back to idle (the board's clear-error)."""
        await self._send("POST", f"/api/agents/{agent_id}/clear-error", content="{}")

    async def reset_session(self, agent_id: str, task_key: str) -> None:
        """Drop the agent's runtime session for one task (an issue), so its next run starts fresh
        from the task's thread and files instead of replaying a session that cannot recover."""
        await self._send(
            "POST",
            f"/api/agents/{agent_id}/runtime-state/reset-session",
            content=json.dumps({"taskKey": task_key}),
        )

    async def instructions(self, agent_id: str, file_path: str) -> InstructionsFile | None:
        path = f"/api/agents/{agent_id}/instructions-bundle/file"
        response = await self._send("GET", path, params={"path": file_path}, allow={404})
        if response.status_code == 404:
            return None
        return self._validate(InstructionsFile, await self._json(response), path)

    async def write_instructions(self, agent_id: str, request: InstructionsWrite) -> None:
        # The key "baseRevisionId" is null for a first write; exclude_none would drop it.
        body = request.model_dump_json(by_alias=True)
        await self._send("PUT", f"/api/agents/{agent_id}/instructions-bundle/file", content=body)

    async def set_flags(self, agent_id: str, request: AgentFlagsRequest) -> None:
        await self._send("PATCH", f"/api/agents/{agent_id}/permissions", content=request.to_json())

    async def set_interactions(self, agent_id: str, request: InteractionFlagsRequest) -> None:
        await self._send(
            "PATCH", f"/api/agents/{agent_id}/interaction-permissions", content=request.to_json()
        )

    async def change_grant(self, agent_id: str, request: GrantChangeRequest) -> None:
        await self._send(
            "PATCH", f"/api/agents/{agent_id}/permission-grants", content=request.to_json()
        )

    async def adapter_test(
        self, company_id: str, runtime: str, config: dict[str, str]
    ) -> AdapterTestReport:
        """The company-level readiness test of a runtime. It runs no agent and no model."""
        path = f"/api/companies/{company_id}/adapters/{runtime}/test-environment"
        response = await self._send(
            "POST", path, content=AdapterTestRequest(adapter_config=config).to_json()
        )
        return self._validate(AdapterTestReport, await self._json(response), path)

    async def desk_projects(self, company_id: str) -> tuple[DeskProject, ...]:
        """The company's projects with their workspaces (the board API)."""
        path = f"/api/companies/{company_id}/projects"
        response = await self._send("GET", path)
        try:
            return _DESK_PROJECTS.validate_json(response.content)
        except ValidationError as error:
            raise ProvisioningError(response.status_code, path, "not a project list") from error

    async def create_desk_project(
        self, company_id: str, request: CreateDeskProjectRequest
    ) -> DeskProject:
        path = f"/api/companies/{company_id}/projects"
        return self._validate(
            DeskProject,
            await self._json(await self._send("POST", path, content=request.to_json())),
            path,
        )

    async def update_desk_workspace(
        self, project_id: str, workspace_id: str, request: DeskWorkspaceRequest
    ) -> None:
        path = f"/api/projects/{project_id}/workspaces/{workspace_id}"
        await self._send("PATCH", path, content=request.to_json())

    async def read_workspace_file(self, issue_id: str, path: str) -> str | None:
        """A file of the issue's runtime workspace, by the board key and read only.

        This is the one extra use of the provisioner's key beyond enrolment: the pinned release
        guards the file-resources routes with a board check, so the Coordinator's key is refused.
        None when the file or the workspace is not there, or is not text. The text is untrusted."""
        chunks: list[bytes] = []
        size = 0
        async with self._ready().stream(
            "GET", f"/api/issues/{issue_id}/file-resources/content", params={"path": path}
        ) as response:
            if response.status_code >= 300:
                return None
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > MAX_WORKSPACE_READ_BYTES:
                    return None  # an answer this large is not a PRD; it is never read whole
                chunks.append(chunk)
        try:
            body = _WorkspaceFile.model_validate_json(b"".join(chunks))
        except ValidationError:
            return None
        return body.content.data if body.content.encoding == "utf8" else None

    async def mint_key(self, agent_id: str, name: str) -> str:
        """A new key for the agent. The caller stores it at once and never logs it."""
        path = f"/api/agents/{agent_id}/keys"
        response = await self._send("POST", path, content=KeyRequest(name=name).to_json())
        return self._validate(AgentKeyRecord, await self._json(response), path).token

    def _ready(self) -> httpx.AsyncClient:
        if self._client is None:
            raise PaperclipError("the provisioning client is not initialised")
        return self._client

    async def _send(
        self,
        method: str,
        path: str,
        *,
        content: str | None = None,
        params: dict[str, str] | None = None,
        allow: frozenset[int] | set[int] = frozenset(),
    ) -> httpx.Response:
        response = await self._ready().request(
            method, path, content=content, params=params, headers=_JSON if content else None
        )
        if response.status_code >= 300 and response.status_code not in allow:
            raise ProvisioningError(response.status_code, path, _short(response))
        return response

    async def _get_as(self, model: type[M], path: str) -> M:
        return self._validate(model, await self._json(await self._send("GET", path)), path)

    async def _json(self, response: httpx.Response) -> dict[str, JsonValue]:
        try:
            return _OBJECT.validate_json(response.content)
        except ValidationError as error:
            raise ProvisioningError(
                response.status_code, str(response.url.path), "not a JSON object"
            ) from error

    @staticmethod
    def _validate(model: type[M], body: object, path: str) -> M:
        try:
            return model.model_validate(body)
        except ValidationError as error:
            raise ProvisioningError(
                200, path, f"unexpected answer ({len(error.errors())} problems)"
            ) from error


class _WorkspaceContent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    encoding: str
    data: str


class _WorkspaceFile(BaseModel):
    """The file-resources content answer: the file's content and how it is encoded."""

    model_config = ConfigDict(extra="ignore")

    content: _WorkspaceContent


MAX_WORKSPACE_READ_BYTES = 600_000
"""The most one workspace read may bring back (the file cap, with room for the answer's envelope)."""


def _short(response: httpx.Response) -> str:
    """The start of an error answer. A key is only ever in an answer that succeeded."""
    return response.text[:_MAX_ERROR_TEXT]
