"""GitHub as the forge identity: the only writer of a work item's branch and pull request.

Mandate's ForgeClient needs exactly two things from GitHub: commit files and deletes to a branch
(`commit_workspace`) and open a ready pull request (`open_pr`; its revise labels only on one that already exists). Both are safe to
repeat: a commit carries a trailer naming (work item, node, visit), and a branch that already holds
the trailer answers with that commit; a pull request is looked up by head and base before it is
created. Merging is not here: a merge at the prd gate goes through MergeService at its rung.
"""

import base64
from urllib.parse import quote

from injector import NoInject, inject
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from src.configs.github_app_settings import GitHubAppSettings
from src.configs.github_forge_settings import GitHubForgeSettings
from src.infra_services.github_app_service import GitHubAppService, GitHubError
from src.models.gate_models import PullRequestRef
from src.models.lane_models import (
    ForgeCommitRequest,
    ForgeCommitResult,
    ForgePullRequestRequest,
    ForgePullRequestResult,
)

TRAILER_KEYS = ("Mandate-Work-Item", "Mandate-Node", "Mandate-Visit")
_MAX_COMMIT_PAGES = 5
_PAGE = 100


class _Rec(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Sha(_Rec):
    sha: str


class _RefObject(_Rec):
    object: _Sha


class _CommitBodyRef(_Rec):
    message: str


class _ListedCommit(_Rec):
    sha: str
    commit: _CommitBodyRef


class _Created(_Rec):
    number: int
    head: _Sha


class _Listed(_Rec):
    number: int
    head: _Sha
    draft: bool


_LISTED_COMMITS = TypeAdapter(list[_ListedCommit])
_LISTED_PULLS = TypeAdapter(list[_Listed])


def commit_trailer(work_item: str, node: str, visit: int) -> str:
    """The trailer a forge commit ends with, so a replay finds its own commit."""
    values = (work_item, node, str(visit))
    return "\n".join(f"{key}: {value}" for key, value in zip(TRAILER_KEYS, values, strict=True))


def message_has_trailer(message: str, trailer: str) -> bool:
    """True when every line of the trailer is, whole, a line of the commit message: visit 1 never
    matches visit 12."""
    lines = {line.strip() for line in message.splitlines()}
    return all(line in lines for line in trailer.splitlines())


class ForgeIdentityError(GitHubError):
    """The forge would act as the signer, or its identity cannot be told apart."""


class GitHubForgeService(GitHubAppService):
    """The forge App's GitHub client."""

    @inject
    def __init__(
        self,
        forge_settings: NoInject[GitHubAppSettings | None] = None,
        signer_settings: NoInject[GitHubAppSettings | None] = None,
    ) -> None:
        settings = (
            forge_settings if forge_settings is not None else GitHubForgeSettings.get_instance()
        )
        super().__init__(settings)
        self._signer = signer_settings

    async def initialize(self) -> None:
        """Refuse to start when the forge App is Mandate's own (the signer's) App."""
        signer = self._signer if self._signer is not None else GitHubAppSettings.get_instance()
        forge_id = self._settings.app_id_file.read_text(encoding="utf-8").strip()
        if forge_id == signer.app_id_file.read_text(encoding="utf-8").strip():
            raise ForgeIdentityError(
                "the forge App is the signer's App: commits and pull requests must be authored "
                "by a different App"
            )
        await super().initialize()

    async def ensure_branch(self, repo: str, branch: str, base: str) -> str:
        """The tip of `branch`, creating it at the tip of `base` when it does not exist."""
        root = f"/repos/{self._settings.owner}/{repo}"
        ref = f"{root}/git/ref/heads/{quote(branch, safe='/')}"
        found = await self._send("GET", ref, None, None, True)
        if found.status_code == 200:
            return self._parse(_RefObject, found).object.sha
        if found.status_code != 404:
            self._raise_for_status(found, ref)
        tip = self._parse(
            _RefObject, await self._get(f"{root}/git/ref/heads/{quote(base, safe='/')}")
        ).object.sha
        await self._post(f"{root}/git/refs", {"ref": f"refs/heads/{branch}", "sha": tip})
        return tip

    async def find_trailer_commit(
        self, repo: str, branch: str, base_tip: str, trailer: str
    ) -> str | None:
        """The commit on the branch whose message carries this trailer, if one is already there.
        Reading stops at the base tip, so only the item's own commits are looked through."""
        path = f"/repos/{self._settings.owner}/{repo}/commits"
        for page in range(1, _MAX_COMMIT_PAGES + 1):
            batch = _LISTED_COMMITS.validate_json(
                (await self._get(path, {"sha": branch, "per_page": _PAGE, "page": page})).content
            )
            for item in batch:
                if item.sha == base_tip:
                    return None
                if message_has_trailer(item.commit.message, trailer):
                    return item.sha
            if len(batch) < _PAGE:
                return None
        return None

    @property
    def owner(self) -> str:
        """The GitHub organisation the programme repos live in."""
        return self._settings.owner

    async def commit_files(
        self, repo: str, branch: str, base: str, request: ForgeCommitRequest
    ) -> ForgeCommitResult:
        """One commit of these files and deletes on the branch, as the forge App. The branch is
        created from `base` first. A commit with this request's trailer already on the branch is
        returned as is (created=False). A commit with no change is never made: files already there as
        they are come back as the branch's tip, not as a new commit."""
        root = f"/repos/{self._settings.owner}/{repo}"
        trailer = commit_trailer(request.work_item, request.node, request.visit)
        base_tip = self._parse(
            _RefObject, await self._get(f"{root}/git/ref/heads/{quote(base, safe='/')}")
        ).object.sha
        tip = await self.ensure_branch(repo, branch, base)
        replay = await self.find_trailer_commit(repo, branch, base_tip, trailer)
        if replay is not None:
            return ForgeCommitResult(sha=replay, created=False)
        tree_base = self._parse(
            _CommitTreeRef, await self._get(f"{root}/git/commits/{tip}")
        ).tree.sha
        entries: list[dict[str, str | None]] = []
        for path, text in sorted(request.files.items()):
            blob = await self._create(
                f"{root}/git/blobs",
                {
                    "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
                    "encoding": "base64",
                },
            )
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob})
        entries += [
            {"path": path, "mode": "100644", "type": "blob", "sha": None}
            for path in sorted(request.deletes)
        ]
        if not entries:
            raise GitHubError("the commit changes nothing")
        tree = await self._create(f"{root}/git/trees", {"base_tree": tree_base, "tree": entries})
        if tree == tree_base:
            # The same files again (a readiness round that found nothing new): nothing to commit.
            return ForgeCommitResult(sha=tip, created=False)
        commit = await self._create(
            f"{root}/git/commits",
            {"message": f"{request.message}\n\n{trailer}", "tree": tree, "parents": [tip]},
        )
        update = f"{root}/git/refs/heads/{quote(branch, safe='/')}"
        self._raise_for_status(
            await self._send("PATCH", update, None, {"sha": commit, "force": False}, False), update
        )
        return ForgeCommitResult(sha=commit, created=True)

    async def branch_exists(self, repo: str, branch: str) -> bool:
        path = f"/repos/{self._settings.owner}/{repo}/git/ref/heads/{quote(branch, safe='/')}"
        found = await self._send("GET", path, None, None, True)
        if found.status_code not in (200, 404):
            self._raise_for_status(found, path)
        return found.status_code == 200

    async def commit_before_removal(self, repo: str, branch: str, path: str) -> str | None:
        """The commit just before the latest change of `path` on the branch (for a file the branch
        has dropped, the last commit that still had it); None when the path never changed."""
        root = f"/repos/{self._settings.owner}/{repo}"
        listed = _LISTED_COMMITS.validate_json(
            (
                await self._get(f"{root}/commits", {"sha": branch, "path": path, "per_page": 1})
            ).content
        )
        if not listed:
            return None
        parents = self._parse(_CommitParents, await self._get(f"{root}/commits/{listed[0].sha}"))
        return parents.parents[0].sha if parents.parents else None

    async def read_tree_files(self, repo: str, ref: str) -> tuple[str, ...]:
        """Every file path at the ref (recursive); a listing GitHub marks truncated is refused."""
        path = f"/repos/{self._settings.owner}/{repo}/git/trees/{quote(ref, safe='/')}"
        answer = self._parse(_Tree, await self._get(path, {"recursive": 1}))
        if answer.truncated:
            raise GitHubError(f"the tree of {repo} at {ref} is too large to list")
        return tuple(item.path for item in answer.tree if item.type == "blob")

    async def open_pull(
        self, repo: str, request: ForgePullRequestRequest
    ) -> ForgePullRequestResult:
        """A ready pull request from the head into the base. One that is already open for the same
        head and base is reused, and only then do the revise labels go on it."""
        root = f"/repos/{self._settings.owner}/{repo}"
        listed = _LISTED_PULLS.validate_json(
            (
                await self._get(
                    f"{root}/pulls",
                    {
                        "state": "open",
                        "head": f"{self._settings.owner}:{request.head}",
                        "base": request.base,
                    },
                )
            ).content
        )
        if listed:
            pull, created = listed[0], False
        else:
            response = await self._send(
                "POST",
                f"{root}/pulls",
                None,
                {
                    "title": request.title,
                    "body": request.body,
                    "head": request.head,
                    "base": request.base,
                    "draft": False,
                },
                False,
            )
            self._raise_for_status(response, f"{root}/pulls")
            made = self._parse(_Created, response)
            pull, created = _Listed(number=made.number, head=made.head, draft=False), True
        if pull.draft:
            raise GitHubError(f"{repo}#{pull.number} is a draft; the pin asks for a ready request")
        ref = PullRequestRef(repo=repo, number=pull.number)
        if not created:
            # An update after review needs re-approval: `*/revised` goes on only a pull request
            # that already exists, never on the first open (open-pr Process 4, `revised-on-open`).
            for label in request.revise_labels:
                await self.add_label(ref, label)
        return ForgePullRequestResult(number=pull.number, head_sha=pull.head.sha, created=created)

    async def _create(self, path: str, body: dict[str, object]) -> str:
        response = await self._send("POST", path, None, body, False)
        self._raise_for_status(response, path)
        try:
            return _Sha.model_validate_json(response.content).sha
        except ValidationError as error:
            raise GitHubError("unexpected answer from GitHub") from error


class _CommitTreeRef(_Rec):
    tree: _Sha


class _CommitParents(_Rec):
    parents: tuple[_Sha, ...]


class _TreeItem(_Rec):
    path: str
    type: str


class _Tree(_Rec):
    tree: list[_TreeItem]
    truncated: bool = False
