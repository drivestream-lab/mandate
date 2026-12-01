"""Keeps one GitHub issue per work item, a one-way copy that Mandate alone writes.

Where. Only the programme's meta repository; the client refuses any other owner and refuses a
pull request number.

Find. The copy of a work item is the issue Mandate's App wrote whose body opens with the hidden
marker for `{initiative}/{id}`; a title is never matched. The ledger holds the idempotency record:
first "pending" (written only when nothing is recorded, before anything is created), then the
issue number. A retry that finds a number reads that issue (it must be Mandate's App's) and puts
the marker back if a person changed it, rather than adopting or creating another.

Serialise. Reading the record, creating the issue and recording its number happen under a
Postgres advisory lock for the work item, held in a transaction, so two processes cannot both
create. A number is never overwritten by pending.

Recover. A pending record without a number means a create may have happened without its number
being kept, or may still be in flight. While the record is younger than the window the sync stops
with a pending error (retry later); after it, every issue is read for the marker (GitHub's
listing and search lag writes by seconds, so nothing younger is trusted as proof of absence).
More than one match stops the sync. A match already recorded for another work item is refused.

Write. Title, body, labels (the contract's v3 labels only) and open or closed are set from the
work item whenever GitHub holds something else. Nothing is ever read back from GitHub into
Mandate: an edit there is overwritten on the next sync.
"""

import hashlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.issue_copies.issue_copy_rules import (
    IssueCopyPendingError,
    IssueCopyRefusedError,
    choose_copy,
    differs,
    marker,
    pending_is_recent,
    require_app_author,
    wanted,
)
from src.infra_services.github_app_service import GitHubAppService, GitHubError
from src.infra_services.postgres_service import PostgresService
from src.models.contract_models import PinnedContract
from src.models.issue_copy_models import IssueCopy, IssueCopyItem, IssueSnapshot
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference, RungType
from src.models.programme_models import Programme
from src.models.signoff_models import MANDATE_ACTOR

ISSUE_COPY_ROLE = "issue-copy"
PENDING = "pending"
"""Recorded before an issue is created; a record still saying this means a create may have
happened without its number being kept."""
PENDING_WINDOW = timedelta(minutes=2)
_WORKFLOW_VERSION = "issue-copy/1"
_EVIDENCE_KIND = "github-issue"


def issue_copy_decision(
    target_version: str, repo: str, choice: str, decided_at: datetime
) -> DecisionRecord:
    """The ledger record of this work item's copy: PENDING, or the issue number."""
    reference = f"{repo}#{choice}"
    return DecisionRecord(
        actor=MANDATE_ACTOR,
        role=ISSUE_COPY_ROLE,
        rung=RungType.L0,
        options_offered=(DecisionOption(option_id=choice, description="The issue copy"),),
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
        decided_at=decided_at,
    )


class IssueCopyService(BaseBusinessService):
    """Creates and updates the issue copy of a work item."""

    def __init__(
        self,
        github: GitHubAppService,
        ledger: LedgerAppendService,
        postgres: PostgresService,
        stamp: VersionStamp,
        pending_window: timedelta = PENDING_WINDOW,
    ) -> None:
        super().__init__()
        self._github = github
        self._ledger = ledger
        self._postgres = postgres
        self._stamp = stamp
        self._window = pending_window

    async def sync(
        self, programme: Programme, pinned: PinnedContract, item: IssueCopyItem
    ) -> IssueCopy:
        """Make the work item's one issue in the programme's meta repo say what Mandate shows;
        create it only when neither the ledger nor the marker knows one."""
        repo = programme.config.meta_repo
        target = wanted(item, pinned.contract)
        target_version = f"{repo}:{item.key}"
        login = await self._github.app_login()
        async with self._claim(target_version):
            number, since = await self._recorded(target_version)
            created = False
            if number is not None:
                current = await self._github.read_issue(repo, number)
                require_app_author(current, login)
            else:
                current = await self._existing_or_none(repo, target_version, item, login, since)
                if current is None:
                    current = await self._github.create_issue(repo, target)
                    created = True
                await self._record(target_version, repo, str(current.number))
            changed = not created and differs(current, target)
            if changed:
                current = await self._github.update_issue(repo, current.number, target)
        return IssueCopy(
            repo=repo, number=current.number, url=current.url, created=created, updated=changed
        )

    @asynccontextmanager
    async def _claim(self, target_version: str) -> AsyncGenerator[None]:
        """Hold this work item's lock in the database until the sync is done."""
        digest = hashlib.sha256(f"issue-copy:{target_version}".encode()).digest()
        key = int.from_bytes(digest[:8], "big", signed=True)
        async with self._postgres.transaction() as session:
            await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
            yield

    async def _recorded(self, target_version: str) -> tuple[int | None, datetime | None]:
        """The issue number the ledger holds, or when PENDING was recorded, or neither."""
        record = await self._ledger.latest_decision_record(
            MANDATE_ACTOR, ISSUE_COPY_ROLE, target_version
        )
        if record is None:
            return None, None
        if record.choice == PENDING:
            return None, record.decided_at
        return int(record.choice), None

    async def _existing_or_none(
        self,
        repo: str,
        target_version: str,
        item: IssueCopyItem,
        login: str,
        pending_since: datetime | None,
    ) -> IssueSnapshot | None:
        """The copy that already exists though no number is recorded, or None when it is safe to
        create one. Nothing is recorded as pending twice, and a number is never replaced by it."""
        if pending_since is None:
            await self._record(target_version, repo, PENDING)
            try:
                candidates = await self._github.search_issues(repo, marker(item.key))
            except GitHubError:
                candidates = await self._github.list_issues(repo)
        else:
            if pending_is_recent(pending_since, datetime.now(UTC), self._window):
                raise IssueCopyPendingError(
                    f"{item.key} has a create recorded at {pending_since.isoformat()}; "
                    f"try again after {self._window}"
                )
            candidates = await self._github.list_issues(repo)
        found = choose_copy(candidates, item.key, login)
        if found is not None:
            recorded = await self._ledger.latest_choices(MANDATE_ACTOR, ISSUE_COPY_ROLE)
            owners = [
                target
                for target, choice in recorded.items()
                if choice == str(found.number)
                and target.startswith(f"{repo}:")
                and target != target_version
            ]
            if owners:
                raise IssueCopyRefusedError(
                    f"#{found.number} is already the copy of {owners[0]}, not of {item.key}"
                )
        return found

    async def _record(self, target_version: str, repo: str, choice: str) -> None:
        """The idempotency record. Called only with PENDING when nothing is recorded."""
        await self._ledger.record_decision_once(
            issue_copy_decision(target_version, repo, choice, datetime.now(UTC)),
            self._stamp,
            f"the issue copy of {target_version} changed",
        )
