"""What the programme workflow's activities run (ADR-003, ADR-009): record a hire trigger before
it takes effect (OPS-03), and hire the programme's agents from the pin's manifest. A cause the
hire cannot get past is raised as HireFailedError, so the workflow records it and does not retry.
"""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.hiring_service import HiringService
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.app_settings import AppSettings
from src.engine.hiring.agent_rules import SkillsMissingError
from src.engine.hiring.manifest_rules import ManifestRefusedError
from src.engine.ledger.idempotency_key import idempotency_key
from src.infra_services.paperclip_service import PaperclipError
from src.models.hiring_models import HireReport
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType, VersionStamp
from src.models.workflow_models import ProgrammeInput, ProgrammeTriggerRecord, RecordedTrigger


class HireFailedError(RuntimeError):
    """A hire step cannot pass; the message is its cause, shown in the readiness."""


class ProgrammeHireService(BaseBusinessService):
    @inject
    def __init__(
        self,
        manifests: HiringManifestService,
        hiring: HiringService,
        ledger: LedgerService,
    ) -> None:
        super().__init__()
        self._manifests = manifests
        self._hiring = hiring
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

    async def hire_agents(self, programme: ProgrammeInput) -> HireReport:
        try:
            loaded = self._manifests.load()
            if loaded.manifest.pin != programme.pin:
                raise HireFailedError(f"the manifest is for {loaded.manifest.pin}")
            return await self._hiring.hire_agents(loaded)
        except (ManifestRefusedError, SkillsMissingError, PaperclipError, LookupError) as error:
            raise HireFailedError(f"{type(error).__name__}: {error}") from error
