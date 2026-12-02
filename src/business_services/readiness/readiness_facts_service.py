"""Records the readiness facts of a promoted PRD before the sign drops their papers, and answers
whether the PRD gate may pass on them.

prayog-skills v3.0.0-rc.5 has the sign at the prd gate delete `docs/readiness/{id}/` in the same
pull request as the Approve (delivery-contract.yaml `close.drop`: `prd-gate: [readiness-report,
question-log]`), so the attested head no longer holds the questions. Mandate therefore reads the
question record and the promoted PRD from the pull request's head while the papers are still
there, and appends the facts to the ledger, tied to the PRD's digest. The check later reads the
ledger, so the drop changes nothing.

The facts are bound to one initiative id (both paths come from the contract's artifact templates
for that id), and while the question record is still on the head it must be the record the facts
were recorded from.

The check, from the sign-gate skill (prd, "NON-NEGOTIABLE" 9): "At `prd`: refuse `unpromoted-prd`
if `docs/prd/{id}.md` is missing. Refuse `unanswered-blocking-question` if a question has
`blocks: true` and empty `answer`." Anything missing or malformed is a refusal with its cause.
Question text is outside content: it is stored marked untrusted and never put in a reason.
Mandate calls the recorder; nothing calls it on a pull request event.
"""

from typing import Protocol

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.artifact_digest_reading import (
    TreeReader,
    file_digest_if_present,
    recompute_digests,
)
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.gates.readiness_rules import (
    HeadQuestions,
    facts_to_record,
    readiness_refusal,
    unpromoted_prd,
)
from src.exceptions.app_exceptions import BaseAppException
from src.models.kernel_models import VersionStamp
from src.models.readiness_models import ReadinessFactsRecord, ReadinessPaths


class ReadinessReader(TreeReader, Protocol):
    """What recording needs from GitHub: git objects, and a file's text at a commit."""

    async def read_file_text(self, repo: str, path: str, ref: str) -> str: ...


class ReadinessFactsRefusedError(BaseAppException):
    """The facts cannot be recorded; the message is the cause. Nothing was written."""

    def __init__(self, reason: str) -> None:
        super().__init__(code="READINESS_FACTS_REFUSED", message=reason, status_code=422)


class ReadinessFactsService(BaseBusinessService):
    """Writes and reads the readiness facts of promoted PRDs. The decisions are the pure rules in
    src/engine/gates/readiness_rules.py; this reads and writes."""

    @inject
    def __init__(self, ledger: LedgerAppendService) -> None:
        super().__init__()
        self._ledger = ledger

    async def record_facts(
        self,
        reader: ReadinessReader,
        repo: str,
        head: str,
        paths: ReadinessPaths,
        stamp: VersionStamp,
    ) -> ReadinessFactsRecord:
        """Read the promoted PRD and the question record of ONE initiative at this head and append
        the facts.

        Refuses, writing nothing, when the PRD is not on the head (`unpromoted-prd`), the question
        record is missing, or it does not parse as the contract's question record. Unanswered
        blocking questions are recorded as they are: the check, not the recorder, holds the gate.
        """
        digests = await recompute_digests(reader, repo, head, [paths.prd_path])
        if isinstance(digests, str):
            raise ReadinessFactsRefusedError(unpromoted_prd(paths.prd_path, digests))
        try:
            text = await reader.read_file_text(repo, paths.questions_path, head)
        except Exception as error:  # an unreadable record is never an empty one
            raise ReadinessFactsRefusedError(
                f"the question record {paths.questions_path} cannot be read at {head} "
                f"({type(error).__name__})"
            ) from error
        record = facts_to_record(repo, head, paths, digests[paths.prd_path], text)
        if isinstance(record, str):
            raise ReadinessFactsRefusedError(record)
        await self._ledger.append_readiness_facts(record, stamp)
        return record

    async def unfinished_reason(
        self, reader: ReadinessReader, repo: str, paths: ReadinessPaths, head: str
    ) -> str | None:
        """Why the PRD gate cannot pass on readiness for this head, or None when it can."""
        digests = await recompute_digests(reader, repo, head, [paths.prd_path])
        if isinstance(digests, str):
            return unpromoted_prd(paths.prd_path, digests)
        prd_digest = digests[paths.prd_path]
        facts = await self._ledger.latest_readiness_facts(repo, paths.prd_path, prd_digest)
        on_head: HeadQuestions | None = None
        digest = await file_digest_if_present(reader, repo, head, paths.questions_path)
        if digest is not None:
            text = await reader.read_file_text(repo, paths.questions_path, head)
            on_head = HeadQuestions(digest, text)
        return readiness_refusal(facts, paths, prd_digest, on_head)
