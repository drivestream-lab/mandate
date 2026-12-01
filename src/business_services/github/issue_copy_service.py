"""Keeps one GitHub issue per work item, a one-way copy that Mandate alone writes.

Find. The copy of a work item is the issue Mandate's App wrote whose body opens with the hidden
marker for `{initiative}/{id}`; a title is never matched. The ledger holds the idempotency record:
first "pending" (written before anything is created), then the issue number. A retry that finds
a number reads that issue instead of creating one, even if someone deleted the marker. Without a
number the marker is searched for before anything is created; after a pending record (a crash
between creating and recording, or an index that lags) every issue is read for it. More than one
match, or a recorded issue that cannot be read, stops the sync; it never creates a second issue.

Write. Title, body, labels (the contract's v3 labels only) and open or closed are set from the
work item whenever GitHub holds something else. Nothing is ever read back from GitHub into
Mandate: an edit there is overwritten on the next sync.
"""

import asyncio
import hashlib
from datetime import UTC, datetime

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.issue_copies.issue_copy_rules import (
    IssueCopyRefusedError,
    carries_marker,
    differs,
    marker,
    wanted,
)
from src.infra_services.github_app_service import GitHubAppService
from src.models.contract_models import PinnedContract
from src.models.issue_copy_models import IssueCopy, IssueCopyItem, IssueSnapshot
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference, RungType
from src.models.signoff_models import MANDATE_ACTOR

ISSUE_COPY_ROLE = "issue-copy"
_WORKFLOW_VERSION = "issue-copy/1"
_EVIDENCE_KIND = "github-issue"
PENDING = "pending"
"""Recorded before an issue is created; a record still saying this means a create may have
happened without its number being kept."""


class IssueCopyService(BaseBusinessService):
    """Creates and updates the issue copy of a work item."""

    def __init__(
        self, github: GitHubAppService, ledger: LedgerAppendService, stamp: VersionStamp
    ) -> None:
        super().__init__()
        self._github = github
        self._ledger = ledger
        self._stamp = stamp
        self._locks: dict[str, asyncio.Lock] = {}

    async def sync(self, repo: str, pinned: PinnedContract, item: IssueCopyItem) -> IssueCopy:
        """Make the work item's one issue in the repo say what Mandate shows; create it only when
        neither the ledger nor the marker knows one."""
        target = wanted(item, pinned.contract)
        target_version = f"{repo}:{item.key}"
        async with self._locks.setdefault(target_version, asyncio.Lock()):
            recorded = await self._recorded(target_version)
            created = False
            if isinstance(recorded, int):
                current = await self._github.read_issue(repo, recorded)
            else:
                if recorded is None:
                    await self._record(target_version, repo, PENDING)
                current = await self._found(repo, item, exhaustive=recorded == PENDING)
                if current is None:
                    current = await self._github.create_issue(repo, target)
                    created = True
                await self._record(target_version, repo, current.number)
            changed = not created and differs(current, target)
            if changed:
                current = await self._github.update_issue(repo, current.number, target)
        return IssueCopy(
            repo=repo, number=current.number, url=current.url, created=created, updated=changed
        )

    async def _recorded(self, target_version: str) -> int | str | None:
        """The issue number the ledger holds, PENDING, or None when nothing was ever recorded."""
        record = await self._ledger.latest_decision_record(
            MANDATE_ACTOR, ISSUE_COPY_ROLE, target_version
        )
        if record is None:
            return None
        return PENDING if record.choice == PENDING else int(record.choice)

    async def _found(
        self, repo: str, item: IssueCopyItem, exhaustive: bool
    ) -> IssueSnapshot | None:
        """The one issue Mandate's App wrote with this item's marker. Text from anyone else is
        not a copy, whatever it says. The search index lags, so an exhaustive look reads every
        issue."""
        login = await self._github.app_login()
        candidates = await self._github.search_issues(repo, marker(item.key))
        if exhaustive:
            candidates = await self._github.list_issues(repo)
        matches = [
            issue
            for issue in candidates
            if issue.author == login and carries_marker(issue.body, item.key)
        ]
        if len(matches) > 1:
            numbers = ", ".join(f"#{issue.number}" for issue in matches)
            raise IssueCopyRefusedError(f"{item.key} has more than one issue in {repo}: {numbers}")
        return matches[0] if matches else None

    async def _record(self, target_version: str, repo: str, issue: int | str) -> None:
        """The idempotency record: this work item's copy is this issue (or is about to be made)."""
        choice = str(issue)
        reference = f"{repo}#{choice}"
        await self._ledger.record_decision_once(
            DecisionRecord(
                actor=MANDATE_ACTOR,
                role=ISSUE_COPY_ROLE,
                rung=RungType.L0,
                options_offered=(
                    DecisionOption(option_id=choice, description="The issue that is the copy"),
                ),
                choice=choice,
                reasons=(f"{reference} is the copy of {target_version}",),
                evidence=(
                    EvidenceReference(
                        kind=_EVIDENCE_KIND,
                        reference=reference,
                        digest=hashlib.sha256(reference.encode("utf-8")).hexdigest(),
                    ),
                ),
                target_version=target_version,
                workflow_version=_WORKFLOW_VERSION,
                model_version="typed-rule",
                decided_at=datetime.now(UTC),
            ),
            self._stamp,
            f"the issue copy of {target_version} changed",
        )
