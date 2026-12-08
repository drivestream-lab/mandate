"""Mandate's client for GitHub, acting as Mandate's App and nothing else.

It reads pull requests (head, labels, ready state, reviews), posts the required check
mandate/gate-decision on a head, and posts a brief or a review request on a pull request. It also
reads what a sweep judges (commits and their merged pull requests, the check's statuses, rulesets,
branch protection) and opens a revert pull request. Applying a label, approving, marking ready and
merging are here for the rungs where Mandate's App is the signer (L2 and L3); the caller decides
when, and the merge always pins the sha. A response that does not fit the expected shape raises;
nothing is guessed.
"""

import base64
import binascii
import time
from collections.abc import Mapping
from datetime import datetime
from urllib.parse import quote

import httpx
from injector import NoInject, inject
from jose import jwt
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from src.configs.github_app_settings import GitHubAppSettings
from src.engine.gates.gate_decision_rules import PAGE_SIZE, next_page
from src.infra_services.base_infra_service import BaseInfraService
from src.logging import get_logger
from src.engine.gates.untrusted_rules import NOT_READ
from src.models.gate_models import (
    AuthoredText,
    CodeFile,
    GitHubContent,
    PullRequestRef,
    UnreadContent,
    UntrustedSourceType,
)
from src.models.merge_gate_models import DiffEntry, DiffStatusType, TimelineEvent
from src.models.reviewers_models import (
    Account,
    Authorship,
    ChangedFiles,
    CommitFact,
    RepositoryFile,
)
from src.models.signoff_models import (
    GATE_DECISION_CONTEXT,
    GateDecisionStateType,
    OpenPull,
    PullRequestSnapshot,
    PullReview,
    ReviewerKindType,
    ReviewStateType,
    TreeEntry,
)

logger = get_logger()

_TOKEN_REFRESH_MARGIN_SECONDS = 5 * 60
"""A token with less than this left is replaced before use."""
_STATUS_DESCRIPTION_LIMIT = 140
_READ_ATTEMPTS = 3
"""Reads and the check status (same state, same effect) are repeated after a dropped
connection or a 5xx; comments and reviews never are."""


class GitHubError(Exception):
    """GitHub refused a call or answered in a shape Mandate does not recognise."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def token_is_fresh(now: float, expires_at: float) -> bool:
    """A cached installation token is used only until five minutes before it expires, by the wall
    clock, so a worker whose host slept past the expiry asks for a new one."""
    return now < expires_at - _TOKEN_REFRESH_MARGIN_SECONDS


class _Record(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Token(_Record):
    token: str
    expires_at: datetime
    """GitHub always says when an installation token expires; an answer without it is not one
    Mandate knows, so it is refused rather than given a guessed lifetime (ER-09)."""

    def __repr__(self) -> str:
        return "_Token(<redacted>)"


class _Head(_Record):
    sha: str


class _TreeItem(_Record):
    path: str
    mode: str
    type: str
    sha: str


class _TreeListing(_Record):
    tree: list[_TreeItem]
    truncated: bool


class _Label(_Record):
    name: str


class _Base(_Record):
    ref: str


class _PullHead(_Record):
    sha: str
    ref: str | None = None


class _Pull(_Record):
    node_id: str
    head: _PullHead
    base: _Base
    draft: bool
    labels: list[_Label]
    merged: bool = False
    merge_commit_sha: str | None = None
    created_at: datetime | None = None


class _User(_Record):
    id: int | None = None
    login: str
    type: ReviewerKindType


class _Review(_Record):
    id: int
    user: _User | None
    state: ReviewStateType
    commit_id: str | None
    body: str | None
    submitted_at: datetime | None


class _ListedPull(_Record):
    number: int
    base: _Base
    head: _Head
    labels: list[_Label]


class _InstallationPermissions(_Record):
    permissions: dict[str, str]


class _App(_Record):
    slug: str


class _Merged(_Record):
    sha: str
    merged: bool


class _Person(_Record):
    login: str


class _Written(_Record):
    """An issue, comment or pull request: where it lives, its text and the account behind it.
    GitHub answers a null user for an account that no longer exists; that is `ghost`."""

    html_url: str
    body: str | None = None
    user: _Person | None = None

    @property
    def author(self) -> str:
        return self.user.login if self.user is not None else "ghost"


class _PullText(_Written):
    title: str


class _CommitBody(_Record):
    message: str


class _PullCommit(_Record):
    html_url: str
    commit: _CommitBody
    author: _Person | None = None
    committer: _Person | None = None

    @property
    def author_login(self) -> str:
        return self.author.login if self.author is not None else "ghost"

    @property
    def committer_login(self) -> str:
        return self.committer.login if self.committer is not None else "ghost"


class _AccountRef(_Record):
    id: int
    login: str
    type: str = "User"


class _PullFacts(_Record):
    changed_files: int
    commits: int
    user: _AccountRef | None = None


class _PullFile(_Record):
    filename: str
    previous_filename: str | None = None


class _AuthoredCommit(_Record):
    commit: _CommitBody
    author: _AccountRef | None = None
    committer: _AccountRef | None = None


class _Contents(_Record):
    type: str
    sha: str
    encoding: str | None = None
    content: str | None = None


class _ChangedFile(_Record):
    filename: str
    patch: str | None = None


class _DismissedReview(_Record):
    review_id: int


class _TimelineItem(_Record):
    event: str | None = None
    id: int | None = None
    created_at: datetime | None = None
    submitted_at: datetime | None = None
    actor: _AccountRef | None = None
    dismissed_review: _DismissedReview | None = None


class _CompareFile(_Record):
    filename: str
    status: str


class _Compare(_Record):
    files: list[_CompareFile] = []


class _CommitItem(_Record):
    sha: str
    parents: list[_Head]


class _FileContent(_Record):
    type: str
    encoding: str
    content: str


class _Branch(_Record):
    commit: _Head


class _EditCount(_Record):
    totalCount: int


class _ReviewEdits(_Record):
    databaseId: int | None
    lastEditedAt: datetime | None
    userContentEdits: _EditCount | None


class _EditPageInfo(_Record):
    hasNextPage: bool
    endCursor: str | None


class _EditedReviews(_Record):
    pageInfo: _EditPageInfo
    nodes: list[_ReviewEdits | None]


class _EditPull(_Record):
    reviews: _EditedReviews


class _EditRepository(_Record):
    pullRequest: _EditPull


class _EditData(_Record):
    repository: _EditRepository


class _EditAnswer(_Record):
    data: _EditData | None = None
    errors: list[dict[str, object]] | None = None


_EDIT_QUERY = (
    "query($owner:String!,$repo:String!,$number:Int!,$after:String){"
    "repository(owner:$owner,name:$repo){pullRequest(number:$number){"
    "reviews(first:100,after:$after){pageInfo{hasNextPage endCursor}"
    "nodes{databaseId lastEditedAt userContentEdits(first:1){totalCount}}}}}}"
)

_TIMELINE = TypeAdapter(list[_TimelineItem])
_COMPARE_FILE_CAP = 300
_TIMELINE_PAGES = 30
_REVIEWS = TypeAdapter(list[_Review])
_OPEN_PULLS = TypeAdapter(list[_ListedPull])
_WRITTEN = TypeAdapter(list[_Written])
_CHANGED_FILES = TypeAdapter(list[_ChangedFile])
_COMMITS = TypeAdapter(list[_PullCommit])
_PULL_FILES = TypeAdapter(list[_PullFile])
_AUTHORED_COMMITS = TypeAdapter(list[_AuthoredCommit])
_TEAM_MEMBERS = TypeAdapter(list[_AccountRef])

_MAX_PAGES = 10
_FILE_PAGES = 30
_FILE_CAP = 3000
_COMMIT_PAGES = 3
_COMMIT_CAP = 250
_MEMBER_PAGES = 50
"""Pages of 100 read from one listing. Beyond that the brief says entries were not read."""


class GitHubAppService(BaseInfraService):
    """GitHub as Mandate's App."""

    @inject
    def __init__(self, settings: NoInject[GitHubAppSettings | None] = None) -> None:
        self._settings = settings if settings is not None else GitHubAppSettings.get_instance()
        self._client: httpx.AsyncClient | None = None
        self._token: str | None = None
        self._token_expires_at = 0.0
        """Wall-clock time (epoch seconds) the token stops working; wall-clock on purpose, because a
        monotonic clock stops while the host sleeps and a long-lived worker would trust a dead token."""

    @property
    def is_initialised(self) -> bool:
        """True once initialize() has opened the client; a call before that raises."""
        return self._client is not None

    @property
    def owner(self) -> str:
        """The organisation Mandate's App works in."""
        return self._settings.owner

    async def initialize(self) -> None:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._settings.api_url.rstrip("/"),
                timeout=self._settings.request_timeout_seconds,
            )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        self._token = None
        self._token_expires_at = 0.0

    async def installation_token(self) -> str:
        """A current installation token, for the services that read GitHub on Mandate's behalf."""
        return await self._token_for_calls()

    async def installation_permissions(self) -> dict[str, str]:
        """The permissions this App's installation holds, read as the App itself (its JWT, not an
        installation token): permission name to `read`, `write` or `admin`."""
        installation = self._settings.installation_id_file.read_text(encoding="utf-8").strip()
        path = f"/app/installations/{installation}"
        response = await self._ready().get(path, headers=_headers(self._app_jwt()))
        self._raise_for_status(response, path)
        return self._parse(_InstallationPermissions, response).permissions

    async def health_check(self) -> bool:
        try:
            await self._token_for_calls()
        except (GitHubError, OSError, httpx.HTTPError):
            return False
        return True

    async def merged_commit(self, ref: PullRequestRef) -> str | None:
        """The merge commit when the pull request has been merged (by anyone), else None."""
        base = f"/repos/{self._settings.owner}/{ref.repo}/pulls/{ref.number}"
        pull = self._parse(_Pull, await self._get(base))
        return pull.merge_commit_sha if pull.merged else None

    async def read_pull_request(self, ref: PullRequestRef) -> PullRequestSnapshot:
        """The pull request's head, labels, ready state and every review."""
        base = f"/repos/{self._settings.owner}/{ref.repo}/pulls/{ref.number}"
        pull = self._parse(_Pull, await self._get(base))
        reviews: list[_Review] = []
        page = 1
        while True:
            response = await self._get(f"{base}/reviews", {"per_page": PAGE_SIZE, "page": page})
            try:
                batch = _REVIEWS.validate_json(response.content)
            except ValidationError as error:
                raise GitHubError(f"unexpected reviews answer for {base}") from error
            reviews += batch
            if len(batch) < PAGE_SIZE:
                break
            page += 1
        edited, listed = await self._edited_reviews(ref)
        return PullRequestSnapshot(
            owner=self._settings.owner,
            ref=ref,
            base_ref=pull.base.ref,
            head_sha=pull.head.sha,
            head_ref=pull.head.ref,
            labels=tuple(label.name for label in pull.labels),
            is_draft=pull.draft,
            reviews=tuple(
                _to_review(item, item.id in edited or item.id not in listed) for item in reviews
            ),
        )

    async def _edited_reviews(self, ref: PullRequestRef) -> tuple[frozenset[int], frozenset[int]]:
        """The ids of reviews whose body was ever edited (by anyone, a deleted revision included),
        and the ids GraphQL listed. A review it did not list is treated as edited by the caller:
        an unreadable history is never clean. A request that fails or answers in another shape
        raises."""
        edited: set[int] = set()
        listed: set[int] = set()
        cursor: str | None = None
        while True:
            body: dict[str, object] = {
                "query": _EDIT_QUERY,
                "variables": {
                    "owner": self._settings.owner,
                    "repo": ref.repo,
                    "number": ref.number,
                    "after": cursor,
                },
            }
            response = await self._send("POST", "/graphql", None, body, True)
            self._raise_for_status(response, "/graphql")
            answer = self._parse(_EditAnswer, response)
            if answer.errors or answer.data is None:
                raise GitHubError("GitHub did not answer the review edit history")
            page = answer.data.repository.pullRequest.reviews
            for node in page.nodes:
                if node is None or node.databaseId is None:
                    raise GitHubError("a review's edit history is unreadable")
                listed.add(node.databaseId)
                touched = node.userContentEdits is not None and node.userContentEdits.totalCount > 0
                if node.lastEditedAt is not None or touched:
                    edited.add(node.databaseId)
            if not page.pageInfo.hasNextPage:
                return frozenset(edited), frozenset(listed)
            cursor = page.pageInfo.endCursor

    async def read_tree_recursive(self, repo: str, commit: str) -> tuple[TreeEntry, ...]:
        """Every entry of a commit's tree, folders included. A cut-off listing raises."""
        path = f"/repos/{self._settings.owner}/{repo}/git/trees/{commit}"
        listing = self._parse(_TreeListing, await self._get(path, {"recursive": "1"}))
        if listing.truncated:
            raise GitHubError(f"the tree of {commit} is too large to list")
        try:
            return tuple(
                TreeEntry(name=item.path, mode=item.mode, type=item.type, sha=item.sha)
                for item in listing.tree
            )
        except ValidationError as error:
            raise GitHubError("unexpected tree entry from GitHub") from error

    async def read_commit_parents(self, repo: str, commit: str) -> tuple[str, ...]:
        """The parents of a commit."""
        path = f"/repos/{self._settings.owner}/{repo}/commits/{commit}"
        return tuple(
            parent.sha for parent in self._parse(_CommitItem, await self._get(path)).parents
        )

    async def compare_commits(
        self, repo: str, base: str, head: str
    ) -> tuple[tuple[DiffEntry, ...], bool]:
        """The files that differ between two commits and whether the listing is complete (GitHub
        lists at most 300)."""
        path = f"/repos/{self._settings.owner}/{repo}/compare/{base}...{head}"
        files = self._parse(_Compare, await self._get(path)).files
        try:
            entries = tuple(
                DiffEntry(path=item.filename, status=DiffStatusType(item.status)) for item in files
            )
        except ValueError as error:
            raise GitHubError(
                "a file of the comparison has a status this code does not know"
            ) from error
        return entries, len(files) < _COMPARE_FILE_CAP

    async def read_pull_created_at(self, ref: PullRequestRef) -> datetime:
        """GitHub's own time for the pull request's creation."""
        path = f"/repos/{self._settings.owner}/{ref.repo}/pulls/{ref.number}"
        created = self._parse(_Pull, await self._get(path)).created_at
        if created is None:
            raise GitHubError("the pull request has no creation time")
        return created

    async def list_timeline(self, ref: PullRequestRef) -> tuple[tuple[TimelineEvent, ...], bool]:
        """The pull request's issue timeline with GitHub's own ids and times, and whether it was
        read to its end. `committed` events carry no id or server time (their dates are the
        commit's) and are left out; any other event without them raises."""
        path = f"/repos/{self._settings.owner}/{ref.repo}/issues/{ref.number}/timeline"
        items, more = await self._all(path, _TIMELINE, max_pages=_TIMELINE_PAGES)
        events: list[TimelineEvent] = []
        for item in items:
            if item.event is None:
                raise GitHubError("a timeline event has no type")
            if item.event == "committed":
                continue
            when = item.created_at or item.submitted_at
            if item.id is None or when is None:
                raise GitHubError(f"the timeline event {item.event} has no id or time")
            events.append(TimelineEvent(event_id=item.id, kind=item.event, created_at=when))
        return tuple(events), not more

    async def read_dismisser(self, ref: PullRequestRef, review_id: int) -> str | None:
        """The login that dismissed a review, from the timeline's dismissal event, or None."""
        path = f"/repos/{self._settings.owner}/{ref.repo}/issues/{ref.number}/timeline"
        items, _ = await self._all(path, _TIMELINE, max_pages=_TIMELINE_PAGES)
        for item in items:
            dismissed = item.dismissed_review
            if item.event == "review_dismissed" and dismissed and dismissed.review_id == review_id:
                return item.actor.login if item.actor is not None else None
        return None

    async def read_head_sha(self, ref: PullRequestRef) -> str:
        """Only the pull request's head commit (when the rest of it cannot be read)."""
        path = f"/repos/{self._settings.owner}/{ref.repo}/pulls/{ref.number}"
        return self._parse(_Pull, await self._get(path)).head.sha

    async def list_open_pulls(self, repo: str, base: str) -> tuple[OpenPull, ...]:
        """Every open pull request into this branch, fork pull requests included."""
        path = f"/repos/{self._settings.owner}/{repo}/pulls"
        found: list[OpenPull] = []
        page: int | None = 1
        while page is not None:
            params: dict[str, int | str] = {
                "state": "open", "base": base, "per_page": PAGE_SIZE, "page": page,
            }  # fmt: skip
            try:
                batch = _OPEN_PULLS.validate_json((await self._get(path, params)).content)
            except ValidationError as error:
                raise GitHubError(f"unexpected answer for {path}") from error
            found += [
                OpenPull(
                    ref=PullRequestRef(repo=repo, number=item.number),
                    base_ref=item.base.ref,
                    head_sha=item.head.sha,
                    labels=tuple(label.name for label in item.labels),
                )
                for item in batch
            ]
            page = next_page(page, len(batch))
        return tuple(found)

    async def read_issue_content(self, repo: str, number: int) -> GitHubContent:
        """An issue's text and every comment on it, each with the account that wrote it."""
        base = f"/repos/{self._settings.owner}/{repo}/issues/{number}"
        issue = self._parse(_Written, await self._get(base))
        texts = [
            AuthoredText(
                source=UntrustedSourceType.ISSUE_TEXT,
                author=issue.author,
                reference=issue.html_url,
                text=issue.body or "",
            )
        ]
        unread: list[UnreadContent] = []
        texts += await self._written_texts(
            f"{base}/comments", UntrustedSourceType.COMMENT, issue.html_url, unread
        )
        return GitHubContent(texts=tuple(texts), unread=tuple(unread))

    async def read_pull_content(self, ref: PullRequestRef) -> GitHubContent:
        """A pull request's title and body, its conversation, reviews and review comments, its
        commit messages, its changed files, and the accounts behind its code (its own and every
        commit's author and committer). Nothing is capped; what cannot be read is listed."""
        base = f"/repos/{self._settings.owner}/{ref.repo}"
        path = f"{base}/pulls/{ref.number}"
        pull = self._parse(_PullText, await self._get(path))
        texts = [
            AuthoredText(
                source=UntrustedSourceType.ISSUE_TEXT,
                author=pull.author,
                reference=pull.html_url,
                text=f"{pull.title}\n\n{pull.body or ''}".strip(),
            )
        ]
        unread: list[UnreadContent] = []
        for listing in (
            f"{base}/issues/{ref.number}/comments",
            f"{path}/comments",
            f"{path}/reviews",
        ):
            texts += await self._written_texts(
                listing, UntrustedSourceType.COMMENT, pull.html_url, unread
            )
        accounts = [pull.author]
        commits, more = await self._all(f"{path}/commits", _COMMITS)
        for commit in commits:
            accounts += [commit.author_login, commit.committer_login]
            texts.append(
                AuthoredText(
                    source=UntrustedSourceType.COMMIT_MESSAGE,
                    author=commit.author_login,
                    reference=commit.html_url,
                    text=commit.commit.message,
                )
            )
        files, more_files = await self._all(f"{path}/files", _CHANGED_FILES)
        for gone, what in ((more, "commits past the page limit"), (more_files, "changed files past the page limit")):  # fmt: skip
            if gone:
                unread.append(UnreadContent(source=UntrustedSourceType.CODE, account=NOT_READ,
                                            reference=pull.html_url, what=what))  # fmt: skip
        return GitHubContent(
            texts=tuple(texts),
            files=tuple(CodeFile(filename=f.filename, patch=f.patch) for f in files),
            code_accounts=tuple(dict.fromkeys(accounts)),
            code_reference=pull.html_url,
            unread=tuple(unread),
        )

    async def _written_texts(
        self,
        path: str,
        source: UntrustedSourceType,
        fallback_reference: str,
        unread: list[UnreadContent],
    ) -> list[AuthoredText]:
        """Every non-empty text of a listing (comments, review comments or reviews)."""
        written, more = await self._all(path, _WRITTEN)
        if more:
            unread.append(UnreadContent(source=source, account=NOT_READ,
                                        reference=fallback_reference,
                                        what=f"entries of {path} past the page limit"))  # fmt: skip
        return [
            AuthoredText(
                source=source, author=item.author, reference=item.html_url, text=item.body or ""
            )
            for item in written
            if item.body
        ]

    async def _all[M: BaseModel](
        self,
        path: str,
        adapter: TypeAdapter[list[M]],
        query: dict[str, int | str] | None = None,
        max_pages: int = _MAX_PAGES,
    ) -> tuple[list[M], bool]:
        """Every page of a listing up to max_pages; True when more remain beyond that."""
        found: list[M] = []
        for page in range(1, max_pages + 1):
            response = await self._get(path, {**(query or {}), "per_page": PAGE_SIZE, "page": page})
            try:
                batch = adapter.validate_json(response.content)
            except ValidationError as error:
                raise GitHubError(f"unexpected answer for {path}") from error
            found += batch
            if len(batch) < PAGE_SIZE:
                return found, False
        return found, True

    async def read_repository_file(self, repo: str, path: str, ref: str) -> RepositoryFile:
        """A path at a commit: its entry kind (file, symlink, submodule, dir), blob and bytes."""
        api = f"/repos/{self._full_name(repo)}/contents/{quote(path, safe='/')}"
        item = self._parse(_Contents, await self._get(api, {"ref": ref}))
        try:
            data = base64.b64decode(item.content or "") if item.encoding == "base64" else b""
        except (binascii.Error, ValueError) as error:
            raise GitHubError(f"{path} at {ref} is not readable") from error
        return RepositoryFile(kind=item.type, blob_sha=item.sha, content=data)

    async def list_changed_files(self, ref: PullRequestRef) -> ChangedFiles:
        """Every path the pull request changes (a rename names both, a deletion counts). The
        listing is complete only when it reaches the count GitHub reports and that count is
        below GitHub's 3000-file cap."""
        base = f"/repos/{self._settings.owner}/{ref.repo}/pulls/{ref.number}"
        facts = self._parse(_PullFacts, await self._get(base))
        files, more = await self._all(f"{base}/files", _PULL_FILES, max_pages=_FILE_PAGES)
        paths = {name for item in files for name in (item.filename, item.previous_filename) if name}
        complete = not more and len(files) == facts.changed_files < _FILE_CAP
        return ChangedFiles(paths=tuple(sorted(paths)), complete=complete)

    async def read_authorship(self, ref: PullRequestRef) -> Authorship:
        """The opener and every commit of the pull request, with the accounts GitHub resolved.
        Complete only when the listing reaches the pull request's commit count (the API stops
        at 250)."""
        base = f"/repos/{self._settings.owner}/{ref.repo}/pulls/{ref.number}"
        facts = self._parse(_PullFacts, await self._get(base))
        listed, more = await self._all(
            f"{base}/commits", _AUTHORED_COMMITS, max_pages=_COMMIT_PAGES
        )
        return Authorship(
            opener=_account(facts.user),
            opener_is_app=facts.user is not None and facts.user.type == "Bot",
            commits=tuple(
                CommitFact(
                    author=_account(item.author),
                    committer=_account(item.committer),
                    author_is_app=item.author is not None and item.author.type == "Bot",
                    committer_is_app=item.committer is not None and item.committer.type == "Bot",
                    message=item.commit.message,
                )
                for item in listed
            ),
            complete=not more and len(listed) == facts.commits <= _COMMIT_CAP,
        )

    async def post_gate_decision(
        self, repo: str, head_sha: str, state: GateDecisionStateType, description: str
    ) -> None:
        """Post mandate/gate-decision on a head commit."""
        path = f"/repos/{self._settings.owner}/{repo}/statuses/{head_sha}"
        body = {
            "state": state.value,
            "context": GATE_DECISION_CONTEXT,
            "description": description[:_STATUS_DESCRIPTION_LIMIT],
        }
        await self._post(path, body, repeatable=True)

    async def add_label(self, ref: PullRequestRef, label: str) -> None:
        """Put a label on a pull request (adding one that is already there changes nothing)."""
        repo = f"/repos/{self._settings.owner}/{ref.repo}"
        await self._post(f"{repo}/issues/{ref.number}/labels", {"labels": [label]}, repeatable=True)

    async def remove_label(self, ref: PullRequestRef, label: str) -> None:
        """Take a label off a pull request. Not repeated: a second attempt would find it gone."""
        repo = f"/repos/{self._settings.owner}/{ref.repo}"
        path = f"{repo}/issues/{ref.number}/labels/{quote(label, safe='')}"
        self._raise_for_status(await self._send("DELETE", path, None, None, False), path)

    async def post_brief(self, pull_request: PullRequestRef, body: str) -> None:
        """Post a gate's brief as a comment on its pull request."""
        repo = f"/repos/{self._settings.owner}/{pull_request.repo}"
        await self._post(f"{repo}/issues/{pull_request.number}/comments", {"body": body})

    async def app_login(self) -> str:
        """The login Mandate's own reviews, statuses and merges carry (the App's slug and [bot])."""
        response = await self._ready().get("/app", headers=_headers(self._app_jwt()))
        self._raise_for_status(response, "/app")
        return f"{self._parse(_App, response).slug}[bot]"

    async def approve_pull(self, ref: PullRequestRef, head_sha: str, body: str) -> None:
        """Approve a pull request on exactly this head, with the attestation as the body."""
        path = f"/repos/{self._settings.owner}/{ref.repo}/pulls/{ref.number}/reviews"
        await self._post(path, {"event": "APPROVE", "commit_id": head_sha, "body": body})

    async def dismiss_review(self, ref: PullRequestRef, review_id: int, message: str) -> None:
        """Dismiss one review of this pull request, with the reason as GitHub's message."""
        path = f"/repos/{self._settings.owner}/{ref.repo}/pulls/{ref.number}/reviews/{review_id}"
        self._raise_for_status(
            await self._send("PUT", f"{path}/dismissals", None, {"message": message}, False), path
        )

    async def merge_pull(self, ref: PullRequestRef, sha: str) -> str:
        """Merge with the sha pinned: GitHub refuses unless the head is exactly this commit and the
        required check passes on it. Returns the merge commit. Never repeated."""
        path = f"/repos/{self._settings.owner}/{ref.repo}/pulls/{ref.number}/merge"
        response = await self._send("PUT", path, None, {"sha": sha, "merge_method": "merge"}, False)
        self._raise_for_status(response, path)
        merged = self._parse(_Merged, response)
        if not merged.merged:
            raise GitHubError(f"GitHub did not merge {ref.repo}#{ref.number}")
        return merged.sha

    async def read_branch_tip(self, repo: str, branch: str) -> str:
        """The commit a branch points at now."""
        path = f"/repos/{self._settings.owner}/{repo}/branches/{quote(branch, safe='')}"
        return self._parse(_Branch, await self._get(path)).commit.sha

    async def read_file_text(self, repo: str, path: str, ref: str) -> str:
        """A file's text at a ref (a bare repo name is in Mandate's organisation)."""
        api_path = f"/repos/{self._full_name(repo)}/contents/{quote(path, safe='/')}"
        answer = self._parse(_FileContent, await self._get(api_path, {"ref": ref}))
        if answer.type != "file" or answer.encoding != "base64":
            raise GitHubError(f"{path} at {ref} is not a readable file")
        try:
            return base64.b64decode(answer.content).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as error:
            raise GitHubError(f"{path} at {ref} is not valid text") from error

    async def resolve_commit(self, repo: str, ref: str) -> str:
        """The commit sha a tag, branch or sha names now; an annotated tag is followed to its commit."""
        path = f"/repos/{self._full_name(repo)}/commits/{quote(ref, safe='/')}"
        return self._parse(_CommitItem, await self._get(path)).sha

    async def read_repository(self, repo: str) -> None:
        """Return when Mandate's App can read the repository; raise GitHubError otherwise."""
        await self._get(f"/repos/{self._full_name(repo)}")

    def _full_name(self, repo: str) -> str:
        return repo if "/" in repo else f"{self._settings.owner}/{repo}"

    def _app_jwt(self) -> str:
        now = int(time.time())
        return jwt.encode(
            {
                "iat": now - 60,
                "exp": now + 540,
                "iss": self._settings.app_id_file.read_text(encoding="utf-8").strip(),
            },
            self._settings.private_key_file.read_text(encoding="utf-8"),
            algorithm="RS256",
        )

    async def _token_for_calls(self) -> str:
        if self._token is not None and token_is_fresh(time.time(), self._token_expires_at):
            return self._token
        client = self._ready()
        app_jwt = self._app_jwt()
        installation = self._settings.installation_id_file.read_text(encoding="utf-8").strip()
        response = await client.post(
            f"/app/installations/{installation}/access_tokens", headers=_headers(app_jwt)
        )
        self._raise_for_status(response, "installation token")
        parsed = self._parse(_Token, response)
        self._token = parsed.token
        self._token_expires_at = parsed.expires_at.timestamp()
        return self._token

    def _forget_token(self) -> None:
        """Drop the cached token so the next call asks GitHub for a new one."""
        self._token = None
        self._token_expires_at = 0.0

    async def _get(self, path: str, params: dict[str, int | str] | None = None) -> httpx.Response:
        response = await self._send("GET", path, params, None, True)
        self._raise_for_status(response, path)
        return response

    async def _post(self, path: str, body: Mapping[str, object], repeatable: bool = False) -> None:
        self._raise_for_status(await self._send("POST", path, None, body, repeatable), path)

    async def _send(
        self,
        method: str,
        path: str,
        params: dict[str, int | str] | None,
        body: Mapping[str, object] | None,
        repeatable: bool,
    ) -> httpx.Response:
        """One call; a repeatable one is tried again after a dropped connection or a 5xx."""
        attempts = _READ_ATTEMPTS if repeatable else 1
        error: httpx.HTTPError | None = None
        response: httpx.Response | None = None
        refreshed = False
        for _ in range(attempts):
            try:
                response = await self._ready().request(
                    method,
                    path,
                    params=params,
                    json=body,
                    headers=_headers(await self._token_for_calls()),
                )
            except httpx.TransportError as caught:
                error, response = caught, None
                continue
            if response.status_code == 401 and not refreshed:
                # The token was refused (revoked, or expired while the worker slept): get a new
                # one and send the same call once more. A 401 means nothing was processed.
                refreshed = True
                self._forget_token()
                try:
                    response = await self._ready().request(
                        method,
                        path,
                        params=params,
                        json=body,
                        headers=_headers(await self._token_for_calls()),
                    )
                except httpx.TransportError as caught:
                    error, response = caught, None
                    continue
            if response.status_code < 500:
                return response
        if response is not None:
            return response
        raise GitHubError(f"GitHub could not be reached for {path}") from error

    def _ready(self) -> httpx.AsyncClient:
        if self._client is None:
            raise GitHubError("the GitHub client is not initialised")
        return self._client

    @staticmethod
    def _raise_for_status(response: httpx.Response, path: str) -> None:
        if not response.is_success:
            raise GitHubError(
                f"GitHub answered {response.status_code} for {path}", response.status_code
            )

    @staticmethod
    def _parse[M: BaseModel](model: type[M], response: httpx.Response) -> M:
        try:
            return model.model_validate_json(response.content)
        except ValidationError as error:
            raise GitHubError("unexpected answer from GitHub") from error


def _account(item: _AccountRef | None) -> Account | None:
    if item is None or item.type == "Bot":
        return None
    return Account(account_id=item.id, login=item.login)


def _to_review(item: _Review, edited: bool) -> PullReview:
    if item.user is None or item.commit_id is None or item.submitted_at is None:
        raise GitHubError("a review is missing its reviewer, commit or time")
    return PullReview(
        review_id=item.id,
        reviewer=item.user.login,
        reviewer_id=item.user.id,
        reviewer_kind=item.user.type,
        state=item.state,
        commit_id=item.commit_id,
        body=item.body or "",
        submitted_at=item.submitted_at,
        edited=edited,
    )


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
