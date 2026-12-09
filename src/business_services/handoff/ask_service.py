"""ask (HND-05, ADR-007, D26): Mandate opens the question or confirmation as a child of the
asking step, assigned to the owner persona's agent, and records who asked whom. Mandate creates
it as the board, which may nest to any depth; the asker needs no right to assign tasks (G3-07).
Only the asking step's assignee may ask (HND-02)."""

import hashlib

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.hiring.hire_stamp import hire_stamp
from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.programme_settings import ProgrammeSettings
from src.engine.handoff.ask_rules import question_body
from src.engine.hiring.agent_rules import agent_name, find_agent
from src.engine.ledger.idempotency_key import idempotency_key
from src.infra_services.paperclip_service import PaperclipService
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType
from src.models.paperclip_models import IssueDraft
from src.models.tool_models import AskAnswer, AskRefusalType, AskStatusType, CallerContext

_MAX_TITLE = 120


class AskService(BaseBusinessService):
    @inject
    def __init__(
        self,
        paperclip: PaperclipService,
        ledger: LedgerService,
        manifests: HiringManifestService,
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._ledger = ledger
        self._manifests = manifests
        self._programme = ProgrammeSettings.get_instance()

    async def ask(
        self, caller: CallerContext, step: str, owner: str, question: str, options: list[str]
    ) -> AskAnswer:
        def refused(refusal: AskRefusalType, line: str) -> AskAnswer:
            return AskAnswer(
                status=AskStatusType.REFUSED,
                refusal=refusal,
                step=step,
                owner=owner,
                next_lines=[line],
            )

        if not caller.issue_id or not caller.agent_id:
            return refused(
                AskRefusalType.NO_ASKING_STEP, "Call ask from the issue you are working."
            )
        asking = await self._paperclip.issue(caller.issue_id)
        if asking.assignee_agent_id != caller.agent_id:
            return refused(AskRefusalType.NOT_THE_ASSIGNEE, "Only the step's assignee may ask.")
        loaded = self._manifests.load()
        manifest = loaded.manifest
        name = self._programme.name
        target = (
            find_agent(await self._paperclip.agents(), agent_name(name, owner))
            if owner in manifest.personas
            else None
        )
        if target is None:
            known = ", ".join(sorted(manifest.personas))
            return refused(AskRefusalType.UNKNOWN_OWNER, f"Name an owner persona: {known}.")
        asker = next(
            (a.name for a in await self._paperclip.agents() if a.id == caller.agent_id),
            caller.agent_id,
        )
        title = f"Question from {asking.identifier}: {question.strip().splitlines()[0]}"
        created = await self._paperclip.create_child_issue(
            asking.id,
            IssueDraft(
                title=title[:_MAX_TITLE],
                description=question_body(question, options, asker, step),
                assignee_agent_id=target.id,
            ),
        )
        digest = hashlib.sha256(created.id.encode()).hexdigest()[:16]
        await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(name, None, owner, 1, f"question-{digest}"),
                entry_type=LedgerEntryType.QUESTION_ASKED,
                programme=name,
                actor=caller.agent_id,
                version_stamp=hire_stamp(loaded.manifest_hash),
                payload={
                    "step": step,
                    "asking_issue": asking.id,
                    "asker": caller.agent_id,
                    "owner": owner,
                    "owner_agent": target.id,
                    "question_issue": created.id,
                    "run": caller.run_id,
                    "gateway_session": caller.gateway_session_id,
                },
            )
        )
        return AskAnswer(
            status=AskStatusType.ASKED,
            step=step,
            owner=owner,
            question_issue_id=created.id,
            question_identifier=created.identifier,
            next_lines=[
                f"Block your issue on {created.identifier}: set its status to blocked with "
                f"blockedByIssueIds [{created.id}], then end the turn. Paperclip wakes you when "
                "the owner finishes it."
            ],
        )
