"""A real work item walked to the prd gate and left there, unsigned, for a journey to sign.

The lane walks the pinned workflow with scripted agents (ADR-022) up to the decider's sign
decision; the decider (mode `stop_at_gate`) escalates that one decision, so the pull request on the
sandbox meta repo is open, its papers pass `check.py prd`, the ledger holds the item and its
steps, and nothing is signed. The journey then drives `MergeGateService` and the check on that
pull request, as the lane's own gate driver does, and acts on GitHub as other people and Apps.
"""

import asyncio
import base64
import time
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel, ConfigDict, TypeAdapter

from src.business_services.gates.gate_decision_check_service import GateDecisionCheckService
from src.business_services.gates.merge_gate_service import GateSigning, MergeGateService
from src.business_services.gates.gate_item_service import GateItemService
from src.business_services.lane.forge_service import ForgeService
from src.business_services.lane.pin_service import LanePinService
from src.engine.gates.reviewers_rules import parse_reviewers
from src.engine.gates.merge_rules import APPROVE_CHOICE, gate_decision_record
from src.engine.workflows.lane_workflow import LaneWorkflow
from src.infra_services.pin_tree_service import PinTreeService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.models.gate_models import PullRequestRef
from src.models.gate_sign_models import SignOutcome
from src.models.lane_models import LaneState, LaneStatusType
from src.models.ledger_models import StoredLedgerEntry
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.sign_a_gate.support import STAMP
from tests.journeys.walk_the_pm_lane.assembly import gate_services, make_worker
from tests.journeys.walk_the_pm_lane.conftest import Lane
from tests.journeys.walk_the_pm_lane.support import start, stored, until

OWNER = "drivestream-lab"
VISIBLE_SECONDS = 30


class _Sha(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sha: str


class _PullInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")
    head: _Sha
    number: int


class _Written(BaseModel):
    model_config = ConfigDict(extra="ignore")
    commit: _Sha


class _Blob(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sha: str


class _Content(BaseModel):
    model_config = ConfigDict(extra="ignore")
    content: str


class _ComparedFile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    filename: str
    status: str


class _Compare(BaseModel):
    model_config = ConfigDict(extra="ignore")
    files: list[_ComparedFile] = []


class _Merged(BaseModel):
    model_config = ConfigDict(extra="ignore")
    merged: bool = False


class _User(BaseModel):
    model_config = ConfigDict(extra="ignore")
    login: str


class Review(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int
    state: str
    body: str | None = None
    commit_id: str | None = None
    user: _User | None = None


_REVIEWS = TypeAdapter(list[Review])


class _Status(BaseModel):
    model_config = ConfigDict(extra="ignore")
    context: str
    state: str
    description: str | None = None


class _Combined(BaseModel):
    model_config = ConfigDict(extra="ignore")
    statuses: list[_Status]


class _Label(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str


_LABELS = TypeAdapter(list[_Label])


def _client(token: str) -> httpx.Client:
    return httpx.Client(
        base_url=f"https://api.github.com/repos/{OWNER}/{META_REPO}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=30,
    )


class MetaPull:
    """The gate's pull request on the sandbox meta repo, and what other people and Apps do to it.
    `mandate` is the gate App's token (reads, edits its own review), `author` the builder App's,
    `other` the challenger App's: a login that is not the gate App."""

    def __init__(self, ref: PullRequestRef, branch: str, mandate: str, author: str, other: str):
        self.ref = ref
        self.branch = branch
        self.mandate = mandate
        self._author = author
        self._other = other
        self.extra: list[int] = []
        self.gate_login = ""

    def head_sha(self) -> str:
        with _client(self.mandate) as client:
            reply = client.get(f"/pulls/{self.ref.number}").raise_for_status()
        return _PullInfo.model_validate_json(reply.content).head.sha

    def push(self, name: str) -> str:
        """A new commit on the branch by the author; returns the head once the pull shows it."""
        with _client(self._author) as client:
            reply = client.put(
                f"/contents/journey-{name}.txt",
                json={
                    "message": f"journey commit {name}",
                    "content": base64.b64encode(name.encode()).decode(),
                    "branch": self.branch,
                },
            ).raise_for_status()
        pushed = _Written.model_validate_json(reply.content).commit.sha
        self._wait_for_head(pushed)
        return pushed

    def force_push_to(self, sha: str) -> None:
        """The author moves the branch back to a commit it had before."""
        with _client(self._author) as client:
            client.patch(
                f"/git/refs/heads/{self.branch}", json={"sha": sha, "force": True}
            ).raise_for_status()
        self._wait_for_head(sha)

    def _wait_for_head(self, sha: str) -> None:
        deadline = time.monotonic() + VISIBLE_SECONDS
        while time.monotonic() < deadline:
            try:
                if self.head_sha() == sha:
                    return
            except httpx.TransportError:
                pass  # a network blip: ask again until the deadline
            time.sleep(1)
        raise TimeoutError(f"the pull request did not move to {sha}")

    def retarget(self, base: str) -> None:
        with _client(self._author) as client:
            client.patch(f"/pulls/{self.ref.number}", json={"base": base}).raise_for_status()

    def open_twin(self, name: str) -> int:
        """Another open pull request into develop whose head is this very commit."""
        branch = f"{self.branch.replace('/', '-')}-{name}"
        with _client(self._author) as client:
            client.post(
                "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": self.head_sha()}
            ).raise_for_status()
            created = client.post(
                "/pulls",
                json={"title": f"[journey] {name}", "head": branch, "base": "develop"},
            ).raise_for_status()
        number = _PullInfo.model_validate_json(created.content).number
        self.extra.append(number)
        return number

    def open_stacked(self, name: str) -> int:
        """A pull request into develop on top of this branch: its history holds this commit but
        its head is a later one."""
        branch = f"{self.branch.replace('/', '-')}-{name}"
        with _client(self._author) as client:
            client.post(
                "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": self.head_sha()}
            ).raise_for_status()
            client.put(
                f"/contents/journey-{name}.txt",
                json={
                    "message": f"stacked {name}",
                    "content": base64.b64encode(name.encode()).decode(),
                    "branch": branch,
                },
            ).raise_for_status()
            created = client.post(
                "/pulls", json={"title": f"[journey] {name}", "head": branch, "base": "develop"}
            ).raise_for_status()
        number = _PullInfo.model_validate_json(created.content).number
        self.extra.append(number)
        return number

    def add_label(self, label: str) -> None:
        with _client(self._author) as client:
            client.post(
                f"/issues/{self.ref.number}/labels", json={"labels": [label]}
            ).raise_for_status()

    def removed_between(self, base: str, head: str) -> list[str]:
        """The paths a range of commits removes (what the drop commit took off the branch)."""
        with _client(self.mandate) as client:
            reply = client.get(f"/compare/{base}...{head}").raise_for_status()
        return [f.filename for f in _Compare.model_validate_json(reply.content).files
                if f.status == "removed"]  # fmt: skip

    def restore(self, paths: list[str], from_sha: str) -> str:
        """The author puts files back on the branch as they were at `from_sha` (one commit each);
        returns the new head. A person re-adding the papers the drop took off."""
        head = self.head_sha()
        for path in paths:
            with _client(self._author) as client:
                old = client.get(f"/contents/{path}", params={"ref": from_sha}).raise_for_status()
                text = base64.b64decode(_Content.model_validate_json(old.content).content)
                reply = client.put(
                    f"/contents/{path}",
                    json={
                        "message": f"journey restores {path}",
                        "content": base64.b64encode(text).decode(),
                        "branch": self.branch,
                    },
                ).raise_for_status()
            head = _Written.model_validate_json(reply.content).commit.sha
        self._wait_for_head(head)
        return head

    def delete_file(self, path: str) -> str:
        """The author deletes a file from the branch; returns the new head."""
        with _client(self._author) as client:
            current = client.get(
                f"/contents/{path}", params={"ref": self.branch}
            ).raise_for_status()
            reply = client.request(
                "DELETE",
                f"/contents/{path}",
                json={
                    "message": f"journey deletes {path}",
                    "sha": _Blob.model_validate_json(current.content).sha,
                    "branch": self.branch,
                },
            ).raise_for_status()
        pushed = _Written.model_validate_json(reply.content).commit.sha
        self._wait_for_head(pushed)
        return pushed

    def push_file(self, path: str, text: str) -> str:
        """The author writes one file on the branch; returns the new head."""
        with _client(self._author) as client:
            reply = client.put(
                f"/contents/{path}",
                json={
                    "message": f"journey writes {path}",
                    "content": base64.b64encode(text.encode()).decode(),
                    "branch": self.branch,
                },
            ).raise_for_status()
        pushed = _Written.model_validate_json(reply.content).commit.sha
        self._wait_for_head(pushed)
        return pushed

    def remove_label(self, label: str) -> None:
        with _client(self._author) as client:
            reply = client.delete(f"/issues/{self.ref.number}/labels/{label}")
            assert reply.status_code in (200, 404), reply.status_code

    def labels(self) -> list[str]:
        with _client(self.mandate) as client:
            reply = client.get(f"/issues/{self.ref.number}/labels").raise_for_status()
        return [label.name for label in _LABELS.validate_json(reply.content)]

    def approve_as_other(self, body: str) -> None:
        """A login that is not the gate App approves the current head."""
        with _client(self._other) as client:
            client.post(
                f"/pulls/{self.ref.number}/reviews",
                json={"commit_id": self.head_sha(), "event": "APPROVE", "body": body},
            ).raise_for_status()

    def reviews(self) -> list[Review]:
        with _client(self.mandate) as client:
            reply = client.get(f"/pulls/{self.ref.number}/reviews").raise_for_status()
        return _REVIEWS.validate_json(reply.content)

    def gate_approves(self) -> list[Review]:
        """The gate App's own Approves that are still standing."""
        return [
            r for r in self.reviews()
            if r.state == "APPROVED" and r.user is not None
            and r.user.login.casefold() == self.gate_login.casefold()
        ]  # fmt: skip

    def edit_review_body(self, review_id: int, body: str) -> None:
        """The gate App edits the body of its own review (only an author can)."""
        with _client(self.mandate) as client:
            client.put(
                f"/pulls/{self.ref.number}/reviews/{review_id}", json={"body": body}
            ).raise_for_status()

    def dismiss_review(self, review_id: int) -> None:
        """A person's dismissal, by hand (done as the author App's login)."""
        with _client(self._author) as client:
            client.put(
                f"/pulls/{self.ref.number}/reviews/{review_id}/dismissals",
                json={"message": "journey: dismissed by hand"},
            ).raise_for_status()

    def merged(self) -> bool:
        with _client(self.mandate) as client:
            reply = client.get(f"/pulls/{self.ref.number}").raise_for_status()
        return bool(_Merged.model_validate_json(reply.content).merged)

    def comments(self) -> list[str]:
        with _client(self.mandate) as client:
            reply = client.get(f"/issues/{self.ref.number}/comments").raise_for_status()
        return [str(c.get("body", "")) for c in reply.json()]

    def comment_as_person(self, body: str) -> None:
        with _client(self._author) as client:
            client.post(
                f"/issues/{self.ref.number}/comments", json={"body": body}
            ).raise_for_status()

    def gate_decision(self, expected: str | None = None) -> _Status | None:
        """The mandate/gate-decision status on the current head, read back from GitHub; with an
        expected state it polls until that state shows."""
        deadline = time.monotonic() + VISIBLE_SECONDS
        while True:
            with _client(self.mandate) as client:
                reply = client.get(f"/commits/{self.head_sha()}/status").raise_for_status()
            found = [s for s in _Combined.model_validate_json(reply.content).statuses
                     if s.context == "mandate/gate-decision"]  # fmt: skip
            current = found[0] if found else None
            if (current is not None and (expected is None or current.state == expected)) or (
                time.monotonic() >= deadline
            ):
                return current
            time.sleep(1)

    def close_extra(self) -> None:
        with _client(self._author) as client:
            for number in self.extra:
                client.patch(f"/pulls/{number}", json={"state": "closed"})


class GateWalk:
    """A work item at its prd gate: the pull request, the services, and the sign as the lane
    drives it (check.py at H, the decider's decision recorded once, then `sign`)."""

    def __init__(
        self,
        lane: Lane,
        state: LaneState,
        github: GitHubAppService,
        pull: MetaPull,
        items: GateItemService,
        merges: MergeGateService,
        checks: GateDecisionCheckService,
    ) -> None:
        self.lane = lane
        self.state = state
        self.github = github
        self.pull = pull
        self._items = items
        self.merges = merges
        self.checks = checks
        self.ref = pull.ref
        self.decider = lane.agents[("intent-decider", "decider")]

    async def signing(self, facts_head: str | None = None, visit: int = 1) -> GateSigning:
        found = await self._items.for_pull(self.ref, self.pull.branch, "develop")
        assert found is not None, (
            "the pull request is the gate of no item",
            self.state.pr_number, self.state.branch, self.state.visits, self.state.meta_repo,
        )  # fmt: skip
        return GateSigning(
            pin=found.pin, state=self.state, ref=self.ref, gate=found.gate,
            facts_head=facts_head or self.pull.head_sha(), member=self.decider,
            decider_model="scripted", visit=visit,
        )  # fmt: skip

    async def decide(self, request: GateSigning) -> None:
        """What the gate driver does before `sign`: check.py at H, then the decision recorded."""
        checked = await self.merges.check_facts(self.github, request)
        assert not isinstance(checked, str), checked
        superseded = await self.merges.decider_input(self.github, request)
        await self.lane.services.ledger.record_decision_once(
            gate_decision_record(
                request.gate, self.ref, request.facts_head, self.decider, APPROVE_CHOICE,
                checked.accepted_risks, superseded, checked.drop, "scripted", datetime.now(UTC),
            ),
            STAMP,
            "the decider changed its decision",
        )  # fmt: skip

    async def sign(self, facts_head: str | None = None, visit: int = 1) -> SignOutcome:
        """The decision and the sign on the current head (or on `facts_head`). The forge's drop
        commit is once per (item, gate, visit): a gate the walk goes through again after a person
        changed the papers is the next visit."""
        request = await self.signing(facts_head, visit)
        await self.decide(request)
        return await self.merges.sign(self.github, request, STAMP)

    async def evaluate(self) -> tuple[str, str]:
        """The check, posted on the current head: its state and reason."""
        outcome = await self.checks.evaluate_and_post(self.github, self.ref, STAMP)
        return outcome.state.value, outcome.reason

    async def steps(self) -> list[str]:
        """The gate steps of this pull request in the ledger, by name."""
        return [str(e.payload.get("step")) for e in await self._entries()]

    async def resume_the_walk(self, seconds: int = 420) -> LaneState:
        """What a person does: resume the waiting item (the API's `resume` signal). The lane runs
        the gate again, which is the next visit; the scripted decider signs it; Mandate signs,
        waits out the window and merges. Returns the item's final state."""
        handle = self.lane.client.get_workflow_handle(f"lane-{self.state.work_item_id}")
        async with make_worker(self.lane.client, self.lane.queue, self.lane.service):
            # One signal, like the API's resume: it must work the first time. The history is
            # kept in the failure message so a lost signal is told apart from a resume that did
            # not re-enter the gate.
            await handle.signal(LaneWorkflow.resume)
            sent_at = time.monotonic()
            while time.monotonic() - sent_at < 120:
                now = await stored(self.lane, self.state.work_item_id)
                if now is not None and now.resumes > self.state.resumes:
                    break
                await asyncio.sleep(2)
            else:
                events = [
                    f"{event.event_id}:{event.event_type}"
                    async for event in handle.fetch_history_events()
                ][-12:]
                description = await handle.describe()
                raise AssertionError(
                    "the first resume signal had no effect in 120s: "
                    f"run {description.run_id}, status {description.status}, last events {events}"
                )
            return await until(
                self.lane,
                self.state.work_item_id,
                {LaneStatusType.COMPLETE, LaneStatusType.FAILED},
                seconds,
            )

    async def evaluations(self) -> list[str]:
        """What each evaluation of this pull request recorded: `passed`, or the failed reasons."""
        return [
            str(e.payload.get("detail")) for e in await self._entries()
            if e.payload.get("step") == "evaluated"
        ]  # fmt: skip

    async def _entries(self) -> list[StoredLedgerEntry]:
        return [
            e for e in await self.lane.services.gate_steps()
            if e.payload.get("pull_request") == self.ref.number
        ]  # fmt: skip


class _Ruleset(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int


class _Check(BaseModel):
    model_config = ConfigDict(extra="ignore")
    context: str


class _RuleParameters(BaseModel):
    model_config = ConfigDict(extra="ignore")
    dismiss_stale_reviews_on_push: bool = False
    required_status_checks: list[_Check] = []


class _Rule(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: str
    parameters: _RuleParameters = _RuleParameters()


class _RulesetDetail(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    enforcement: str
    rules: list[_Rule] = []


_RULESETS = TypeAdapter(list[_Ruleset])


async def sandbox_differences(walk: GateWalk) -> list[str]:
    """Where the sandbox meta repo differs from what the pin says GitHub carries (read only, as
    the gate App): REVIEWERS on develop, the pin's labels, the base ruleset. Empty when they match;
    a journey fails naming each difference and never changes a ruleset or a file to make it match.
    """
    item = await walk.signing()
    pin = item.pin
    differences: list[str] = []
    role = pin.contract.merge_gates[item.gate].merge.partition("-into-")[0]
    file = await walk.github.read_repository_file(META_REPO, "REVIEWERS", "develop")
    found = parse_reviewers(file.content, OWNER) if file.kind == "file" else ()
    # The decider of a line is the pin's (by path, in the mandate profile), never the owner the
    # sandbox's team names; paths, modes and the absence of a threshold above 1 must match.
    have = sorted((e.path, e.mode.value) for e in found if (e.threshold or 1) == 1)
    want = sorted((line.path, line.mode.value) for line in pin.contract.github.reviewers[role])
    if have != want or len(have) != len(found):
        differences.append(f"REVIEWERS on develop {have} is not the pin's {want} for role {role}")
    with _client(walk.pull.mandate) as client:
        labels = {
            str(entry["name"])
            for entry in client.get("/labels", params={"per_page": 100}).raise_for_status().json()
        }
        gates = pin.contract.merge_gates
        other = {g for g in gates if gates[g].merge.partition("-into-")[0] != role}
        missing = sorted(
            label.name
            for label in pin.contract.github.labels
            if label.name.partition("/")[0] not in other and label.name not in labels
        )
        if missing:
            differences.append(f"the pin's labels are missing from the sandbox: {missing}")
        listed = client.get("/rulesets")
        if listed.status_code != 200:
            differences.append(f"the base ruleset could not be read ({listed.status_code})")
        else:
            rules: list[_Rule] = []
            for ruleset in _RULESETS.validate_json(listed.content):
                detail = client.get(f"/rulesets/{ruleset.id}").raise_for_status()
                parsed = _RulesetDetail.model_validate_json(detail.content)
                if parsed.enforcement == "active":
                    rules += parsed.rules
            pulls = [r for r in rules if r.type == "pull_request"]
            if not any(r.parameters.dismiss_stale_reviews_on_push for r in pulls):
                differences.append("the base ruleset lacks dismiss_stale_reviews_on_push")
            required = [
                check.context
                for r in rules
                if r.type == "required_status_checks"
                for check in r.parameters.required_status_checks
            ]
            if "mandate/gate-decision" not in required:
                differences.append("the base ruleset does not require mandate/gate-decision")
    return differences


async def walk_to_the_gate(
    lane: Lane,
    github: GitHubAppService,
    repository_access: GitHubRepositoryAccessService,
    mandate: str,
    author: str,
    other: str,
) -> GateWalk:
    """Run the lane to the gate and leave the pull request open and unsigned."""
    async with make_worker(lane.client, lane.queue, lane.service):
        item = await start(lane)
        done = await until(
            lane, item, {LaneStatusType.WAITING_FOR_HUMAN, LaneStatusType.FAILED}, 1500
        )
    assert done.status is LaneStatusType.WAITING_FOR_HUMAN, (done.waiting_reason, done.history)
    assert done.node == "prd" and done.pr_number is not None, (done.node, done.history)
    merges, checks = gate_services(
        lane.postgres,
        repository_access,
        ForgeService(lane.forge_github),
        lane.services.ledger,
        PinTreeService(lane.pin_tree),
    )
    items = GateItemService(
        lane.postgres, lane.items, LanePinService(repository_access), lane.services.repository
    )
    ref = PullRequestRef(repo=META_REPO, number=done.pr_number)
    pull = MetaPull(ref, done.branch, mandate, author, other)
    pull.gate_login = await github.app_login()
    walk = GateWalk(lane, done, github, pull, items, merges, checks)
    differences = await sandbox_differences(walk)
    assert not differences, differences
    return walk
