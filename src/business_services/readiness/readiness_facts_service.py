"""Records the readiness facts of a promoted PRD before the sign drops their papers, and answers
whether the PRD gate may pass on them.

prayog-skills v3.0.0-rc.5 has the sign at the prd gate delete `docs/readiness/{id}/` in the same
pull request as the Approve (delivery-contract.yaml `close.drop`: `prd-gate: [readiness-report,
question-log]`), so the attested head no longer holds the questions. Mandate therefore reads the
question record and the promoted PRD from the pull request's head while the papers are still
there, and appends the facts to the ledger, tied to the PRD's digest. The check later reads the
ledger, so the drop changes nothing.

The check, from the sign-gate skill (prd, "NON-NEGOTIABLE" 9): "At `prd`: refuse `unpromoted-prd`
if `docs/prd/{id}.md` is missing. Refuse `unanswered-blocking-question` if a question has
`blocks: true` and empty `answer`." Anything missing or malformed is a refusal with its cause.
Question text is outside content: it is stored marked untrusted and never put in a reason.
Mandate calls the recorder; nothing calls it on a pull request event.
"""

from typing import Protocol

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.artifact_digest_reading import TreeReader, recompute_digests
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.gates.readiness_rules import (
    read_questions,
    unanswered_blocking_question,
    unpromoted_prd,
)
from src.engine.gates.digest_rules import file_digest
from src.exceptions.app_exceptions import BaseAppException
from src.models.kernel_models import VersionStamp
from src.models.readiness_models import ReadinessFactsRecord


class ReadinessReader(TreeReader, Protocol):
    """What recording needs from GitHub: git objects, and a file's text at a commit."""

    async def read_file_text(self, repo: str, path: str, ref: str) -> str: ...


class ReadinessFactsRefusedError(BaseAppException):
    """The facts cannot be recorded; the message is the cause. Nothing was written."""

    def __init__(self, reason: str) -> None:
        super().__init__(code="READINESS_FACTS_REFUSED", message=reason, status_code=422)


class ReadinessFactsService(BaseBusinessService):
    """Writes and reads the readiness facts of promoted PRDs."""

    @inject
    def __init__(self, ledger: LedgerAppendService) -> None:
        super().__init__()
        self._ledger = ledger

    async def record_facts(
        self,
        reader: ReadinessReader,
        repo: str,
        head: str,
        prd_path: str,
        questions_path: str,
        stamp: VersionStamp,
    ) -> ReadinessFactsRecord:
        """Read the promoted PRD and the question record at this head and append the facts.

        Refuses, writing nothing, when the PRD is not on the head (`unpromoted-prd`), the question
        record is missing, or it does not parse as the contract's question record. Unanswered
        blocking questions are recorded as they are: the check, not the recorder, holds the gate.
        """
        digests = await recompute_digests(reader, repo, head, [prd_path])
        if isinstance(digests, str):
            raise ReadinessFactsRefusedError(unpromoted_prd(prd_path, digests))
        try:
            text = await reader.read_file_text(repo, questions_path, head)
        except Exception as error:  # an unreadable record is never an empty one
            raise ReadinessFactsRefusedError(
                f"the question record {questions_path} cannot be read at {head} "
                f"({type(error).__name__})"
            ) from error
        questions = read_questions(text)
        if isinstance(questions, str):
            raise ReadinessFactsRefusedError(questions)
        record = ReadinessFactsRecord(
            repo=repo,
            head_sha=head,
            prd_path=prd_path,
            prd_digest=digests[prd_path],
            questions_path=questions_path,
            questions_digest=file_digest(text.encode("utf-8")),
            questions=questions,
        )
        await self._ledger.append_readiness_facts(record, stamp)
        return record

    async def unfinished_reason(
        self, reader: TreeReader, repo: str, prd_path: str, head: str
    ) -> str | None:
        """Why the PRD gate cannot pass on readiness for this head, or None when it can.

        The promoted PRD must be on the head; the ledger must hold facts for that PRD's digest;
        and none of the facts' `blocks: true` questions may have an empty answer.
        """
        digests = await recompute_digests(reader, repo, head, [prd_path])
        if isinstance(digests, str):
            return unpromoted_prd(prd_path, digests)
        facts = await self._ledger.latest_readiness_facts(repo, prd_path, digests[prd_path])
        if facts is None:
            return (
                f"no readiness facts are recorded for {prd_path} at digest {digests[prd_path]}; "
                "they are recorded from the head before the sign drops the readiness papers"
            )
        if facts.unanswered_blocking:
            return unanswered_blocking_question(facts.unanswered_blocking)
        return None
