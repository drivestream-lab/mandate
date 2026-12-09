"""What the programme workflow's activities run (ADR-003, ADR-009): record a hire trigger before
it takes effect (OPS-03), and hire the programme's agents from the pin's manifest. A cause the
hire cannot get past is raised as HireFailedError, so the workflow records it and does not retry.
"""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.hiring_service import HiringService
from src.business_services.hiring.profile_check_service import ProfileCheckService
from src.business_services.hiring.readiness_service import ReadinessService
from src.business_services.hiring.tool_access_service import ToolAccessService
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.app_settings import AppSettings
from src.engine.hiring.agent_rules import SkillsMissingError
from src.engine.hiring.manifest_rules import ManifestRefusedError
from src.engine.ledger.idempotency_key import idempotency_key
from src.infra_services.paperclip_service import PaperclipError
from src.models.hiring_models import (
    ConnectionKeyType,
    HireReport,
    LoadedManifest,
    ProfileCheckReport,
    ReadinessReport,
    ToolAccessReport,
)
from src.infra_services.github_app_service import GitHubError
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType, VersionStamp
from src.engine.hiring.tool_access_rules import ToolMissingError
from src.models.workflow_models import (
    HireStepRequest,
    ProgrammeInput,
    ProgrammeTriggerRecord,
    ReadinessRecord,
    RecordedTrigger,
)

_HIRE_ERRORS = (
    ManifestRefusedError,
    SkillsMissingError,
    ToolMissingError,
    PaperclipError,
    GitHubError,
    LookupError,
)


class HireFailedError(RuntimeError):
    """A hire step cannot pass; the message is its cause, shown in the readiness."""


class ProgrammeHireService(BaseBusinessService):
    @inject
    def __init__(
        self,
        manifests: HiringManifestService,
        hiring: HiringService,
        tools: ToolAccessService,
        profiles: ProfileCheckService,
        readiness: ReadinessService,
        ledger: LedgerService,
    ) -> None:
        super().__init__()
        self._manifests = manifests
        self._hiring = hiring
        self._tools = tools
        self._profiles = profiles
        self._readiness = readiness
        self._ledger = ledger
        self._release = AppSettings.get_instance().release

    async def record_trigger(self, record: ProgrammeTriggerRecord) -> RecordedTrigger:
        programme = record.programme
        draft = LedgerEntryDraft(
            idempotency_key=idempotency_key(
                programme.programme, None, None, record.sequence, "programme-hire"
            ),
            entry_type=LedgerEntryType.PROGRAMME_TRIGGER,
            programme=programme.programme,
            actor=record.trigger.operator,
            version_stamp=VersionStamp(
                pin=programme.pin,
                paperclip_build=programme.paperclip_build,
                mandate_release=self._release,
            ),
            payload={"trigger": "hire", "reason": record.trigger.reason},
        )
        return RecordedTrigger(entry=await self._ledger.record(draft))

    def _manifest(self, programme: ProgrammeInput, manifest_hash: str | None) -> LoadedManifest:
        loaded = self._manifests.load()
        if loaded.manifest.pin != programme.pin:
            raise HireFailedError(f"the manifest is for {loaded.manifest.pin}")
        if manifest_hash is not None and loaded.manifest_hash != manifest_hash:
            raise HireFailedError("the manifest changed during the hire: hire again")
        return loaded

    async def hire_agents(self, programme: ProgrammeInput) -> HireReport:
        try:
            return await self._hiring.hire_agents(self._manifest(programme, None))
        except _HIRE_ERRORS as error:
            raise HireFailedError(f"{type(error).__name__}: {error}") from error

    async def set_tool_access(self, request: HireStepRequest) -> ToolAccessReport:
        try:
            loaded = self._manifest(request.programme, request.manifest_hash)
            return await self._tools.register(loaded, request.agent_ids)
        except _HIRE_ERRORS as error:
            raise HireFailedError(f"{type(error).__name__}: {error}") from error

    async def check_profiles(self, request: HireStepRequest) -> ProfileCheckReport:
        try:
            loaded = self._manifest(request.programme, request.manifest_hash)
            connections = {ConnectionKeyType(k): v for k, v in request.connections.items()}
            return await self._profiles.check(loaded, request.agent_ids, connections)
        except _HIRE_ERRORS as error:
            raise HireFailedError(f"{type(error).__name__}: {error}") from error

    async def check_readiness(self, request: HireStepRequest) -> ReadinessReport:
        try:
            loaded = self._manifest(request.programme, request.manifest_hash)
            return await self._readiness.check(loaded, request.agent_ids)
        except _HIRE_ERRORS as error:
            raise HireFailedError(f"{type(error).__name__}: {error}") from error

    async def record_readiness(self, record: ReadinessRecord) -> RecordedTrigger:
        return RecordedTrigger(entry=await self._readiness.record(record))
