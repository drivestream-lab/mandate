"""Activities for PoC 6 (G0 scratch, deleted in G2): the desk, the pin's scripts and the Apps.

Every GitHub write goes through one of Mandate's Apps (forge = mandate-test-2, gate =
mandate-test) with the REST API; tokens never reach the desk, Paperclip or an agent, except that
`attest.py` runs `gh pr view` and gets the gate App's token as GH_TOKEN for that one container run.
The desk is the Docker volume the agents write in; Mandate reads it and fast-forwards it to the
commits its Apps made, so agents always work on the pull request's head.
"""

from __future__ import annotations

import asyncio
import base64
import contextvars
import json
import os
import time
from dataclasses import dataclass, field

from temporalio import activity

import github_app
from github_app import AppRoleType

DESK_VOLUME = "mandate-sandbox-desk"
DESK_IMAGE = "mandate-poc-desk:g0-6"
DESK_ROOT = "/desk/mandate-sandbox"
SHARED_DESK = f"{DESK_ROOT}/mandate-sandbox-meta"  # the clone; INIT-MANDATE-901 keeps it
LEGACY_SHARED = {"INIT-MANDATE-901"}


def desk_for(initiative: str) -> str:
    """One desk per initiative (C1/ADR-006): a git worktree at /desk/mandate-sandbox/<id>."""
    return SHARED_DESK if initiative in LEGACY_SHARED else f"{DESK_ROOT}/{initiative}"


def desk_for_branch(branch: str) -> str:
    return desk_for(branch.removeprefix("initiative/"))


# The desk of the activity running in this task; each activity sets it first thing.
_WD: contextvars.ContextVar[str] = contextvars.ContextVar("desk")
REPO = "drivestream-lab/mandate-sandbox-meta"
CHECK_SCRIPT = "prayog-skills/scripts/check.py"
ATTEST_SCRIPT = "prayog-skills/scripts/attest.py"
GATE_CONTEXT = "mandate/gate-decision"


@dataclass
class DeskRun:
    exit_code: int
    out: str
    err: str
    duration_ms: int


async def _desk(args: list[str], *, wd: str = "", rw: bool = False, gh_token: str = "") -> DeskRun:
    """Run one command in the desk image, as uid 502 (the desk's owner), in the meta checkout."""
    wd = wd or _WD.get()
    env = dict(os.environ)
    cmd = ["docker", "run", "--rm", "-u", "502:502", "-e", "HOME=/tmp",
           "-e", "GIT_CONFIG_COUNT=1", "-e", "GIT_CONFIG_KEY_0=safe.directory",
           "-e", "GIT_CONFIG_VALUE_0=*",
           "-v", f"{DESK_VOLUME}:/desk{'' if rw else ':ro'}", "-w", wd]
    if gh_token:
        env["GH_TOKEN"] = gh_token  # value from this process's env, never on the command line
        cmd += ["-e", "GH_TOKEN"]
    cmd += [DESK_IMAGE, *args]
    started = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        *cmd, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, err = await proc.communicate()
    return DeskRun(proc.returncode if proc.returncode is not None else -1, out.decode(),
                   err.decode(), int((time.monotonic() - started) * 1000))


async def _git(*args: str, wd: str = "", rw: bool = False) -> str:
    run = await _desk(["git", *args], wd=wd, rw=rw)
    if run.exit_code != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {run.err.strip()[-400:]}")
    return run.out.strip()


# ---------------------------------------------------------------- check.py


@dataclass
class CheckInput:
    step: str
    initiative: str
    ref: str = ""


@dataclass
class CheckOutput:
    exit_code: int
    verdict: str
    findings: list[dict[str, str]]
    next_lines: list[str]
    handoff_path: str
    outcome: str
    drop: list[str]
    accepted_risks: list[str]
    duration_ms: int
    usage_error: str


@activity.defn
async def run_check(inp: CheckInput) -> CheckOutput:
    """Run the pin's check.py on the desk (read-only mount), at the working tree or at a ref."""
    _WD.set(desk_for(inp.initiative))
    args = ["python3", CHECK_SCRIPT, inp.step, inp.initiative, "--json"]
    if inp.ref:
        args += ["--ref", inp.ref]
    run = await _desk(args)
    if run.exit_code == 2 or not run.out.strip():
        return CheckOutput(run.exit_code, "USAGE", [], [], "", "", [], [], run.duration_ms,
                           run.err[-500:])
    data = json.loads(run.out)
    handoff = data.get("handoff") or {}
    return CheckOutput(
        exit_code=run.exit_code,
        verdict=str(data.get("verdict", "")),
        findings=[{"code": str(f["code"]), "message": str(f["message"])} for f in data["findings"]],
        next_lines=[str(n) for n in data.get("next", [])],
        handoff_path=str(handoff.get("path", "")),
        outcome=str(data.get("outcome") or ""),
        drop=[str(d) for d in data.get("drop", [])],
        accepted_risks=[str(r) for r in data.get("accepted_risks", [])],
        duration_ms=run.duration_ms,
        usage_error="",
    )


# ---------------------------------------------------------------- the desk


@dataclass
class DeskSyncInput:
    branch: str
    expected_sha: str


@activity.defn
async def desk_sync(inp: DeskSyncInput) -> str:
    """Put the desk on `branch` at the remote head, which must be `expected_sha`. Refuses a dirty desk."""
    _WD.set(desk_for_branch(inp.branch))
    if await _git("status", "--porcelain"):
        raise RuntimeError("the desk has uncommitted changes; Mandate does not move a dirty desk")
    await _git("fetch", "-q", "origin", inp.branch, rw=True)
    fetched = await _git("rev-parse", "FETCH_HEAD")
    if fetched != inp.expected_sha:
        raise RuntimeError(f"origin {inp.branch} is {fetched}, expected {inp.expected_sha}")
    await _git("checkout", "-q", "-B", inp.branch, fetched, rw=True)
    return fetched


async def _desk_follow(branch: str, new_sha: str) -> None:
    """After an App commit made from the desk's own files, move the desk's branch to it, keeping files."""
    await _git("fetch", "-q", "origin", branch, rw=True)
    if await _git("rev-parse", "FETCH_HEAD") != new_sha:
        raise RuntimeError(f"origin {branch} is not at {new_sha} after the commit")
    await _git("reset", "-q", "--mixed", new_sha, rw=True)
    if await _git("status", "--porcelain"):
        raise RuntimeError("the desk differs from the commit Mandate just made")


# ---------------------------------------------------------------- commits through the Apps


def _api_commit(role: AppRoleType, branch: str, parent: str, message: str,
                files: dict[str, str | None]) -> str:
    """One commit on `branch` on top of `parent` (fast-forward only). None deletes a path."""
    with github_app.client(role) as gh:
        ref = gh.get(f"/repos/{REPO}/git/ref/heads/{branch}")
        ref.raise_for_status()
        if ref.json()["object"]["sha"] != parent:
            raise RuntimeError(f"{branch} moved: it is {ref.json()['object']['sha']}, not {parent}")
        base_tree = gh.get(f"/repos/{REPO}/git/commits/{parent}").json()["tree"]["sha"]
        tree: list[dict[str, object]] = []
        for path, content in sorted(files.items()):
            entry: dict[str, object] = {"path": path, "mode": "100644", "type": "blob"}
            if content is None:
                entry["sha"] = None
            else:
                blob = gh.post(f"/repos/{REPO}/git/blobs", json={
                    "content": base64.b64encode(content.encode()).decode(), "encoding": "base64"})
                blob.raise_for_status()
                entry["sha"] = blob.json()["sha"]
            tree.append(entry)
        new_tree = gh.post(f"/repos/{REPO}/git/trees", json={"base_tree": base_tree, "tree": tree})
        new_tree.raise_for_status()
        commit = gh.post(f"/repos/{REPO}/git/commits", json={
            "message": message, "tree": new_tree.json()["sha"], "parents": [parent]})
        commit.raise_for_status()
        sha = str(commit.json()["sha"])
        upd = gh.patch(f"/repos/{REPO}/git/refs/heads/{branch}", json={"sha": sha, "force": False})
        upd.raise_for_status()
        return sha


@dataclass
class ForgeCommitInput:
    initiative: str
    step: str
    branch: str
    allowed_paths: list[str]
    message: str


@dataclass
class ForgeCommitOutput:
    status: str  # pushed | nothing-to-commit | refused
    refusal: str
    commit_sha: str
    parent_sha: str
    paths: list[str]
    app: str


@activity.defn
async def forge_commit(inp: ForgeCommitInput) -> ForgeCommitOutput:
    """Commit what the agent wrote on the desk, as the forge App, on the pull request's branch.

    Only the step's own artifact paths may change; anything else on the desk refuses the commit.
    """
    _WD.set(desk_for(inp.initiative))
    app = "mandate-test-2[bot]"
    head = await _git("rev-parse", "HEAD")
    branch = await _git("rev-parse", "--abbrev-ref", "HEAD")
    if branch != inp.branch:
        return ForgeCommitOutput("refused", "wrong-branch", "", head, [], app)
    # -z, unstripped: a modified tracked file is " M path"; stripping the output once cut the
    # first path's first letter and refused the step (finding 9).
    run = await _desk(["git", "status", "--porcelain", "-z", "--untracked-files=all"])
    if run.exit_code != 0:
        raise RuntimeError(f"git status failed: {run.err.strip()[-400:]}")
    changed = sorted(e[3:] for e in run.out.split("\0") if len(e) > 3)
    if not changed:
        return ForgeCommitOutput("nothing-to-commit", "", "", head, [], app)
    stray = [p for p in changed if not any(p == a or (a.endswith("/") and p.startswith(a))
                                           for a in inp.allowed_paths)]
    if stray:
        return ForgeCommitOutput("refused", f"paths-outside-step: {', '.join(stray)}", "", head,
                                 changed, app)
    files: dict[str, str | None] = {}
    for path in changed:
        run = await _desk(["cat", path])
        files[path] = run.out if run.exit_code == 0 else None
    sha = await asyncio.to_thread(_api_commit, AppRoleType.FORGE, inp.branch, head, inp.message, files)
    await _desk_follow(inp.branch, sha)
    return ForgeCommitOutput("pushed", "", sha, head, changed, app)


@dataclass
class StartBranchInput:
    branch: str
    base: str


@activity.defn
async def forge_start_branch(inp: StartBranchInput) -> str:
    """Create the initiative's branch from the base as the forge App, and put the desk on it."""
    def create() -> str:
        with github_app.client(AppRoleType.FORGE) as gh:
            base = gh.get(f"/repos/{REPO}/git/ref/heads/{inp.base}")
            base.raise_for_status()
            sha = str(base.json()["object"]["sha"])
            r = gh.post(f"/repos/{REPO}/git/refs", json={"ref": f"refs/heads/{inp.branch}", "sha": sha})
            r.raise_for_status()
            return sha
    sha = await asyncio.to_thread(create)
    wd = desk_for_branch(inp.branch)
    await _git("fetch", "-q", "origin", inp.branch, wd=SHARED_DESK, rw=True)
    await _git("worktree", "add", "-q", "-B", inp.branch, wd, "FETCH_HEAD", wd=SHARED_DESK, rw=True)
    await _git("submodule", "update", "--init", "--reference", f"{SHARED_DESK}/prayog-skills",
               "prayog-skills", wd=wd, rw=True)
    return sha


@dataclass
class OpenPrInput:
    branch: str
    base: str
    title: str
    body_path: str
    authorized_by: str


@dataclass
class OpenPrOutput:
    number: int
    url: str
    head_sha: str


@activity.defn
async def forge_open_pr(inp: OpenPrInput) -> OpenPrOutput:
    """prd-pr-action (authorization: explicit): open a ready pull request as the forge App."""
    _WD.set(desk_for_branch(inp.branch))
    run = await _desk(["cat", inp.body_path])
    if run.exit_code != 0:
        raise RuntimeError(f"{inp.body_path} is not on the desk")
    body = (f"{run.out}\n\n---\nOpened by Mandate's forge (mandate-test-2) at `prd-pr-action`, "
            f"authorised by {inp.authorized_by}.")

    def open_pr() -> OpenPrOutput:
        with github_app.client(AppRoleType.FORGE) as gh:
            r = gh.post(f"/repos/{REPO}/pulls", json={
                "title": inp.title, "head": inp.branch, "base": inp.base, "body": body[:65000],
                "draft": False})
            r.raise_for_status()
            j = r.json()
            return OpenPrOutput(int(j["number"]), str(j["html_url"]), str(j["head"]["sha"]))
    return await asyncio.to_thread(open_pr)


@dataclass
class StagedPushInput:
    branch: str
    path: str
    line: str
    message: str


@activity.defn
async def forge_staged_push(inp: StagedPushInput) -> ForgeCommitOutput:
    """The dismissal demo: one forge commit after the approval, on a non-gated sandbox file."""
    _WD.set(desk_for_branch(inp.branch))
    head = await _git("rev-parse", "HEAD")
    run = await _desk(["cat", inp.path])
    if run.exit_code != 0:
        raise RuntimeError(f"{inp.path} is not on the desk")
    content = run.out + inp.line + "\n"
    sha = await asyncio.to_thread(_api_commit, AppRoleType.FORGE, inp.branch, head, inp.message,
                                  {inp.path: content})
    await _git("fetch", "-q", "origin", inp.branch, rw=True)
    await _git("reset", "-q", "--hard", sha, rw=True)
    return ForgeCommitOutput("pushed", "", sha, head, [inp.path], "mandate-test-2[bot]")


@dataclass
class GateDropInput:
    branch: str
    head: str
    drop: list[str]
    message: str


@dataclass
class GateDropOutput:
    head_after: str
    dropped_files: list[str]


@activity.defn
async def gate_drop(inp: GateDropInput) -> GateDropOutput:
    """sign-gate rule 12 (b): commit every drop path as the next commit, as the gate App."""
    _WD.set(desk_for_branch(inp.branch))
    listed = await _git("ls-files", "--", *inp.drop) if inp.drop else ""
    files = sorted(p for p in listed.splitlines() if p)
    if not files:
        return GateDropOutput(inp.head, [])
    sha = await asyncio.to_thread(_api_commit, AppRoleType.GATE, inp.branch, inp.head, inp.message,
                                  {p: None for p in files})
    await _git("fetch", "-q", "origin", inp.branch, rw=True)
    await _git("reset", "-q", "--hard", sha, rw=True)
    return GateDropOutput(sha, files)


@dataclass
class DiffInput:
    initiative: str
    base: str
    head: str
    gated_paths: list[str]


@dataclass
class DiffOutput:
    changed: list[str]
    gated_blobs_base: dict[str, str]
    gated_blobs_head: dict[str, str]


@activity.defn
async def desk_diff(inp: DiffInput) -> DiffOutput:
    """Which paths changed between two commits, and the blob ids of the gated artifacts at each."""
    _WD.set(desk_for(inp.initiative))
    changed = sorted(p for p in (await _git("diff", "--name-only", inp.base, inp.head)).splitlines() if p)
    base: dict[str, str] = {}
    head: dict[str, str] = {}
    for path in inp.gated_paths:
        base[path] = await _git("rev-parse", f"{inp.base}:{path}")
        head[path] = await _git("rev-parse", f"{inp.head}:{path}")
    return DiffOutput(changed, base, head)


@dataclass
class AttestInput:
    gate: str
    initiative: str
    pr: int
    facts_ref: str
    model: str


@activity.defn
async def attest(inp: AttestInput) -> str:
    """sign-gate rule 12 (d): the pin's attest.py prints the attestation on the desk's head."""
    _WD.set(desk_for(inp.initiative))
    token = await asyncio.to_thread(github_app.installation_token, AppRoleType.GATE)
    run = await _desk(["python3", ATTEST_SCRIPT, inp.gate, inp.initiative, "--pr", str(inp.pr),
                       "--facts-ref", inp.facts_ref, "--profile", "mandate"], gh_token=token)
    if run.exit_code != 0 or "attestation:" not in run.out:
        raise RuntimeError(f"attest.py failed: {run.out.strip()[-400:]} {run.err.strip()[-200:]}")
    return run.out.replace("model: <recorded at sign time>", f"model: {inp.model}").strip()


# ---------------------------------------------------------------- the pull request, as the gate App


@dataclass
class PrFacts:
    number: int
    state: str
    draft: bool
    head_sha: str
    head_ref: str
    author: str
    labels: list[str]


@activity.defn
async def gate_pr_facts(pr: int) -> PrFacts:
    def read() -> PrFacts:
        with github_app.client(AppRoleType.GATE) as gh:
            r = gh.get(f"/repos/{REPO}/pulls/{pr}")
            r.raise_for_status()
            p = r.json()
            return PrFacts(pr, p["state"], bool(p["draft"]), p["head"]["sha"], p["head"]["ref"],
                           p["user"]["login"], [lb["name"] for lb in p["labels"]])
    return await asyncio.to_thread(read)


@dataclass
class GateStatusInput:
    sha: str
    state: str  # pending | success | failure
    description: str
    target_url: str


@activity.defn
async def gate_status(inp: GateStatusInput) -> int:
    def post() -> int:
        with github_app.client(AppRoleType.GATE) as gh:
            r = gh.post(f"/repos/{REPO}/statuses/{inp.sha}", json={
                "state": inp.state, "context": GATE_CONTEXT,
                "description": inp.description[:140], "target_url": inp.target_url})
            r.raise_for_status()
            return int(r.json()["id"])
    return await asyncio.to_thread(post)


@dataclass
class GatePublishInput:
    pr: int
    head: str
    approve: bool
    review_body: str
    comment_body: str
    labels_add: list[str]
    labels_remove: list[str]


@dataclass
class GatePublishOutput:
    review_id: int
    review_url: str
    comment_url: str
    labels: list[str]


@activity.defn
async def gate_publish(inp: GatePublishInput) -> GatePublishOutput:
    """The Approve review carrying the attestation (rule 5), the decider's reasons, the labels (13)."""
    def publish() -> GatePublishOutput:
        with github_app.client(AppRoleType.GATE) as gh:
            review_id, review_url = 0, ""
            if inp.approve:
                r = gh.post(f"/repos/{REPO}/pulls/{inp.pr}/reviews", json={
                    "commit_id": inp.head, "event": "APPROVE", "body": inp.review_body})
                r.raise_for_status()
                review_id, review_url = int(r.json()["id"]), str(r.json()["html_url"])
            c = gh.post(f"/repos/{REPO}/issues/{inp.pr}/comments", json={"body": inp.comment_body})
            c.raise_for_status()
            for label in inp.labels_remove:
                gh.delete(f"/repos/{REPO}/issues/{inp.pr}/labels/{label}")  # 404 when absent is fine
            labels: list[str] = []
            if inp.labels_add:
                lr = gh.post(f"/repos/{REPO}/issues/{inp.pr}/labels", json={"labels": inp.labels_add})
                lr.raise_for_status()
                labels = [lb["name"] for lb in lr.json()]
            return GatePublishOutput(review_id, review_url, str(c.json()["html_url"]), labels)
    return await asyncio.to_thread(publish)


@dataclass
class ReviewRow:
    id: int
    user: str
    state: str
    commit_id: str
    submitted_at: str


@dataclass
class ReviewsOutput:
    reviews: list[ReviewRow] = field(default_factory=lambda: list[ReviewRow]())


@activity.defn
async def pr_reviews(pr: int) -> ReviewsOutput:
    def read() -> ReviewsOutput:
        with github_app.client(AppRoleType.GATE) as gh:
            r = gh.get(f"/repos/{REPO}/pulls/{pr}/reviews")
            r.raise_for_status()
            return ReviewsOutput([ReviewRow(int(x["id"]), x["user"]["login"], x["state"],
                                            x.get("commit_id") or "", x.get("submitted_at") or "")
                                  for x in r.json()])
    return await asyncio.to_thread(read)


ALL_ACTIVITIES = [run_check, desk_sync, forge_commit, forge_start_branch, forge_open_pr, forge_staged_push, gate_drop, desk_diff,
                  attest, gate_pr_facts, gate_status, gate_publish, pr_reviews]
