"""What the W2 verify removes from the sandbox repositories first, and how it is committed.

The rules are pure and run on a listing of the repository's tree, so a file that is already gone
is simply not in the plan and a repository that is already clean has an empty one (running the
cleanup again changes nothing). The commit is built from the repository's develop with the git
data API: one commit deletes the files and rewrites the two documents, and a branch points at it.
Opening the pull request and passing it through Mandate's check are the verify script's business.
"""

import base64
import re
from collections.abc import Iterable
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ConfigDict

OWNER = "drivestream-lab"
SVC = "mandate-sandbox-svc"
META = "mandate-sandbox-meta"

_SKELETON_RUN = r"[0-9a-f]{10}"
_SVC_PATTERNS = (
    re.compile(rf"^\.github/workflows/walking-skeleton-{_SKELETON_RUN}\.yml$"),
    re.compile(rf"^walking-skeleton-{_SKELETON_RUN}\.txt$"),
)
_META_EXACT = frozenset(
    {
        "mandate-merges.txt",
        "mandate-merges-moved.txt",
        "planning/README.md",
        "prd/README.md",
        "wiki/Home.md",
        "work/INIT-EXAMPLE-001.yaml",
        "work/README.md",
    }
)
_META_PATTERNS = (re.compile(rf"^prd/toy-prd-{_SKELETON_RUN}\.md$"),)

_README_STEP = "5. PM work in `prd/`, `work/` → push to `develop`"
_README_STEP_NOW = (
    "5. PM work in `docs/outline/`, `docs/prd/` and `docs/readiness/` → open a pull request "
    "into `develop`"
)
_README_KEPT = "(preserves `prd/`, `work/`, `config/`)"
_README_KEPT_NOW = "(preserves `docs/`, `config/`)"
_AGENTS_PRDS = "- PRDs: `prd/`"
_AGENTS_PRDS_NOW = "- PRDs: `docs/prd/`"
_AGENTS_REPORTS = "- Reports and impact maps: `prd/reports/`"
_AGENTS_REPORTS_NOW = "- Readiness reports: `docs/readiness/`"

README = "README.md"
AGENTS = "AGENTS.md"


def removals(repo: str, paths: Iterable[str]) -> tuple[str, ...]:
    """The files of the repository's develop the cleanup removes, sorted; none for another repo."""
    if repo == SVC:
        return tuple(sorted(p for p in paths if any(r.match(p) for r in _SVC_PATTERNS)))
    if repo == META:
        return tuple(
            sorted(p for p in paths if p in _META_EXACT or any(r.match(p) for r in _META_PATTERNS))
        )
    raise ValueError(f"{repo} is not a sandbox repository")


def readme_text_now(text: str) -> str:
    """The meta README without the lines that describe the removed prd/ and work/ folders."""
    return text.replace(_README_STEP, _README_STEP_NOW).replace(_README_KEPT, _README_KEPT_NOW)


def agents_text_now(text: str) -> str:
    """The meta AGENTS.md with the two repository-truth lines that named prd/ pointing at docs/."""
    return text.replace(_AGENTS_PRDS, _AGENTS_PRDS_NOW).replace(
        _AGENTS_REPORTS, _AGENTS_REPORTS_NOW
    )


@dataclass(frozen=True)
class CleanupPlan:
    """What one repository's cleanup commit does: files it deletes and files it rewrites."""

    repo: str
    deletes: tuple[str, ...]
    rewrites: tuple[tuple[str, str], ...]

    @property
    def is_clean(self) -> bool:
        return not self.deletes and not self.rewrites


class _Entry(BaseModel):
    model_config = ConfigDict(extra="ignore")
    path: str
    type: str
    sha: str


class _Tree(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sha: str
    truncated: bool = False
    tree: tuple[_Entry, ...] = ()


class _Blob(BaseModel):
    model_config = ConfigDict(extra="ignore")
    content: str


class _Sha(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sha: str


class _Commit(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sha: str
    tree: _Sha


class _RefObject(BaseModel):
    model_config = ConfigDict(extra="ignore")
    object: _Sha


def _client(repo: str, token: str) -> httpx.Client:
    return httpx.Client(
        base_url=f"https://api.github.com/repos/{OWNER}/{repo}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=30,
    )


def plan_cleanup(repo: str, token: str) -> CleanupPlan:
    """Read the repository's develop and say what is left to remove or rewrite."""
    with _client(repo, token) as http:
        listing = _Tree.model_validate_json(
            http.get("/git/trees/develop", params={"recursive": "1"}).raise_for_status().content
        )
        if listing.truncated:
            raise RuntimeError(f"the tree of {repo} develop is too large to list")
        blobs = {e.path: e.sha for e in listing.tree if e.type == "blob"}
        rewrites: list[tuple[str, str]] = []
        if repo == META:
            for path, convert in ((README, readme_text_now), (AGENTS, agents_text_now)):
                if path not in blobs:
                    continue
                blob = _Blob.model_validate_json(
                    http.get(f"/git/blobs/{blobs[path]}").raise_for_status().content
                )
                text = base64.b64decode(blob.content).decode("utf-8")
                if convert(text) != text:
                    rewrites.append((path, convert(text)))
    return CleanupPlan(repo, removals(repo, blobs), tuple(rewrites))


def commit_cleanup(plan: CleanupPlan, token: str, branch: str, message: str) -> str:
    """Commit the plan on top of develop and point a new branch at it; returns the commit."""
    with _client(plan.repo, token) as http:
        tip = _RefObject.model_validate_json(
            http.get("/git/ref/heads/develop").raise_for_status().content
        ).object.sha
        base = _Commit.model_validate_json(
            http.get(f"/git/commits/{tip}").raise_for_status().content
        )
        entries: list[dict[str, str | None]] = [
            {"path": path, "mode": "100644", "type": "blob", "sha": None} for path in plan.deletes
        ]
        for path, text in plan.rewrites:
            written: dict[str, str | None] = {
                "path": path,
                "mode": "100644",
                "type": "blob",
                "content": text,
            }
            entries.append(written)
        tree = _Sha.model_validate_json(
            http.post("/git/trees", json={"base_tree": base.tree.sha, "tree": entries})
            .raise_for_status()
            .content
        )
        commit = _Sha.model_validate_json(
            http.post("/git/commits", json={"message": message, "tree": tree.sha, "parents": [tip]})
            .raise_for_status()
            .content
        ).sha
        http.post(
            "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": commit}
        ).raise_for_status()
    return commit
