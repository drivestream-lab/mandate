"""ask (HND-05, ADR-007, D26): Mandate opens the question or confirmation as a child of the
asking issue, assigned to the owner the pin names, and records who asked whom. Mandate creates it
as the board, which may nest to any depth; the asker needs no right to assign tasks (G3-07). Only
the asking issue's assignee may ask (HND-02), and only from inside the initiative's tree.

A step may ask more than once: each question is added to the step's blockers (Paperclip's
blockParentUntilDone), and the answer lists every question the step still waits on, so the asker
blocks on all of them. Asking an open question again returns it. When the asker next calls a tool,
each finished question's answer (the owner's last comment) is recorded by id and digest.
"""

import hashlib

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_service import LedgerService
from src.business_services.ledger.version_stamp import act_stamp
from src.business_services.pin.pin_service import PinService
from src.configs.programme_settings import ProgrammeSettings
from src.engine.handoff.ask_rules import (
    QUESTION_PREFIX,
    OwnerRefusedError,
    block_lines,
    in_initiative,
    question_body,
    question_owner,
    question_title,
)
from src.engine.hiring.agent_rules import agent_name, find_agent
from src.engine.ledger.idempotency_key import idempotency_key
from src.infra_services.paperclip_service import PaperclipService
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType
from src.models.paperclip_models import Issue, IssueDraft, IssueStatusType
from src.models.tool_models import AskAnswer, AskRefusalType, AskStatusType, CallerContext

_MAX_DEPTH = 12
_ENDED = (IssueStatusType.DONE, IssueStatusType.CANCELLED)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class AskService(BaseBusinessService):
    @inject
    def __init__(
        self, paperclip: PaperclipService, ledger: LedgerService, pins: PinService
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._ledger = ledger
        self._pins = pins
        self._programme = ProgrammeSettings.get_instance()

    async def ask(
        self,
        caller: CallerContext,
        initiative: str,
        step: str,
        owner: str,
        question: str,
        options: list[str],
    ) -> AskAnswer:
        def refused(refusal: AskRefusalType, line: str) -> AskAnswer:
            return AskAnswer(
                status=AskStatusType.REFUSED,
                refusal=refusal,
                initiative=initiative,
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
        root = await self.root_of(asking)
        if not in_initiative(initiative, root.title):
            return refused(
                AskRefusalType.OUTSIDE_INITIATIVE,
                f"Your issue is not under {initiative}'s tree; ask from the step you work.",
            )
        try:
            persona = question_owner(self._pins.pin, self._pins.manifest.manifest, owner)
        except OwnerRefusedError as error:
            return refused(AskRefusalType.UNKNOWN_OWNER, str(error))
        agents = await self._paperclip.agents()
        target = find_agent(agents, agent_name(self._programme.name, persona))
        if target is None:
            return refused(AskRefusalType.UNKNOWN_OWNER, f"{persona} is not hired.")
        await self.record_answers(initiative, asking, root)
        asker = next((a.name for a in agents if a.id == caller.agent_id), caller.agent_id)
        kind = owner if owner in self._pins.pin.contract.decision_kinds else None
        title = question_title(asking.identifier, question)
        open_now = await self._open_questions(asking.id)
        created = next((q for q in open_now if q.title == title), None)
        if created is None:
            created = await self._paperclip.create_child_issue(
                asking.id,
                IssueDraft(
                    title=title,
                    description=question_body(question, options, asker, step, kind),
                    assignee_agent_id=target.id,
                    block_parent_until_done=True,
                ),
            )
            open_now.append(created)
            await self._record(
                initiative,
                step,
                f"question-{_digest(created.id)[:16]}",
                LedgerEntryType.QUESTION_ASKED,
                caller.agent_id,
                {
                    "root_issue_id": root.id,
                    "step": step,
                    "asking_issue": asking.id,
                    "asker": caller.agent_id,
                    "owner": owner,
                    "owner_persona": persona,
                    "decision_kind": kind,
                    "owner_agent": target.id,
                    "question_issue": created.id,
                    "run": caller.run_id,
                    "gateway_session": caller.gateway_session_id,
                },
            )
        return AskAnswer(
            status=AskStatusType.ASKED,
            initiative=initiative,
            step=step,
            owner=owner,
            owner_persona=persona,
            question_issue_id=created.id,
            question_identifier=created.identifier,
            next_lines=block_lines([(q.id, q.identifier) for q in open_now]),
        )

    async def record_answers(self, initiative: str, asking: Issue, root: Issue) -> int:
        """Record each finished question under the asking issue: the owner's last comment by id
        and digest, once. Returns how many were recorded now or before."""
        recorded = 0
        for child in await self._paperclip.children(asking.id):
            if not child.title.startswith(QUESTION_PREFIX) or child.status not in _ENDED:
                continue
            comments = [
                c
                for c in await self._paperclip.comments(child.id)
                if c.author_agent_id is not None and c.author_agent_id == child.assignee_agent_id
            ]
            last = max(comments, key=lambda c: c.created_at) if comments else None
            await self._record(
                initiative,
                None,
                f"answer-{_digest(child.id)[:16]}",
                LedgerEntryType.QUESTION_ANSWERED,
                child.assignee_agent_id or "unknown",
                {
                    "root_issue_id": root.id,
                    "asking_issue": asking.id,
                    "question_issue": child.id,
                    "status": child.status.value,
                    "answer_comment": last.id if last else None,
                    "answer_digest": _digest(last.body) if last else None,
                },
            )
            recorded += 1
        return recorded

    async def root_of(self, issue: Issue) -> Issue:
        current = issue
        for _ in range(_MAX_DEPTH):
            if current.parent_id is None:
                return current
            current = await self._paperclip.issue(current.parent_id)
        raise RuntimeError(f"{issue.identifier} is nested deeper than {_MAX_DEPTH}")

    async def _open_questions(self, asking_id: str) -> list[Issue]:
        return [
            child
            for child in await self._paperclip.children(asking_id)
            if child.title.startswith(QUESTION_PREFIX) and child.status not in _ENDED
        ]

    async def _record(
        self,
        initiative: str,
        step: str | None,
        act: str,
        entry_type: LedgerEntryType,
        actor: str,
        payload: dict[str, str | None],
    ) -> None:
        name = self._programme.name
        await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(name, initiative, step, 1, act),
                entry_type=entry_type,
                programme=name,
                initiative=initiative,
                step=step,
                actor=actor,
                version_stamp=act_stamp(self._pins.pin, self._pins.manifest.manifest_hash),
                payload=dict(payload),
            )
        )
