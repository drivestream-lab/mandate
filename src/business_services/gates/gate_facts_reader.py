"""Reads everything mandate/gate-decision judges on one pull request (design w2-r6b-gate-wiring
3.1). It only reads: GitHub, the pin's scripts on a clean checkout of the head, and the ledger's
steps. What it cannot read it leaves as None, which the verdict fails; it never guesses.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.lane.pin_scripts import PinScripts, PinScriptsError
from src.engine.gates.approve_body_rules import read_approve_record
from src.engine.gates.gate_sign_rules import sign_entry_of
from src.engine.gates.merge_gate_rules import mandate_profile, profile_adr_dir
from src.engine.gates.plain_yaml import mapping_of, read_plain_yaml
from src.engine.gates.reviewers_rules import ReviewersRefusal, parse_reviewers
from src.engine.lane.pin_script_rules import PinScriptRefusedError, attest_record, trusted_check
from src.infra_services.gate_checkout_service import GateCheckoutError, GateCheckoutService
from src.infra_services.github_app_service import GitHubError
from src.models.contract_models import PinnedContract
from src.models.gate_models import PullRequestRef
from src.models.gate_sign_models import GateStep
from src.models.merge_gate_models import (
    DropEntry,
    GateDecisionFacts,
    GateReview,
    PushScan,
    ReviewersAtBase,
    TimelineEvent,
)
from src.models.pin_script_models import (
    AttestRecord,
    CheckExpectation,
    CheckResult,
    PinTree,
)
from src.models.reviewers_models import ChangedFiles, RepositoryFile
from src.models.signoff_models import PullRequestSnapshot, PullReview, ReviewStateType, TreeEntry

REVIEWERS_PATH = "REVIEWERS"
PROFILE_PATH = ".harness/profile.yaml"
SYMLINK_MODE = "120000"


class PinTreeProvider(Protocol):
    """The pin's scripts folder at the pinned commit (the lane's pin tree service)."""

    async def pin_tree(self) -> PinTree: ...


class GateGitHubClient(Protocol):
    """What reading a gate needs from GitHub."""

    @property
    def owner(self) -> str: ...

    async def app_login(self) -> str: ...

    async def installation_token(self) -> str: ...

    async def read_pull_request(self, ref: PullRequestRef) -> PullRequestSnapshot: ...

    async def read_repository_file(self, repo: str, path: str, ref: str) -> RepositoryFile: ...

    async def list_changed_files(self, ref: PullRequestRef) -> ChangedFiles: ...

    async def read_commit_parents(self, repo: str, commit: str) -> tuple[str, ...]: ...

    async def read_tree_recursive(self, repo: str, commit: str) -> tuple[TreeEntry, ...]: ...

    async def list_timeline(
        self, ref: PullRequestRef
    ) -> tuple[tuple[TimelineEvent, ...], bool]: ...

    async def read_pull_created_at(self, ref: PullRequestRef) -> datetime: ...


def symlink_flags(tree: Sequence[TreeEntry], paths: Sequence[str]) -> tuple[DropEntry, ...]:
    """Each path with whether the tree holds a symlink at it, under it (a folder), or on the way
    to it."""
    links = [entry.name for entry in tree if entry.mode == SYMLINK_MODE]
    out: list[DropEntry] = []
    for path in paths:
        plain = path.removesuffix("/")
        linked = any(
            plain == link or plain.startswith(link + "/") or link.startswith(plain + "/")
            for link in links
        )
        out.append(DropEntry(path=path, is_symlink=linked))
    return tuple(out)


def front_matter_field(text: str, field: str) -> str | None:
    """A field of a document's `---` front matter, read as text, or None."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = lines[1:].index("---") + 1
    except ValueError:
        return None
    read = read_plain_yaml("\n".join(lines[1:end]))
    top = mapping_of(read.document)
    value = top.get(field) if top is not None and read.problem is None else None
    return value if isinstance(value, str) and value else None


class GateFactsReader(BaseBusinessService):
    """Builds `GateDecisionFacts` for a pull request at a gate."""

    @inject
    def __init__(
        self, scripts: PinScripts, pin_trees: PinTreeProvider, checkouts: GateCheckoutService
    ) -> None:
        super().__init__()
        self._scripts = scripts
        self._pin_trees = pin_trees
        self._checkouts = checkouts

    async def read(
        self,
        github: GateGitHubClient,
        pin: PinnedContract,
        ref: PullRequestRef,
        gate: str,
        item_id: str,
        repo_role: str,
        steps: Sequence[GateStep],
    ) -> GateDecisionFacts:
        snapshot = await github.read_pull_request(ref)
        gate_app = await github.app_login()
        reviews = tuple(self._gate_review(r, gate_app) for r in snapshot.reviews)
        latest = _latest_gate_approve(reviews, gate_app)
        record = latest.attestation if latest is not None else None
        facts_head = record.facts_head if record is not None else None
        check: CheckResult | None = None
        re_attest: AttestRecord | None = None
        if facts_head is not None and latest is not None and latest.commit_id == snapshot.head_sha:
            check, re_attest = await self._run_scripts(
                github, pin, ref, gate, item_id, snapshot.head_sha, facts_head
            )
        parents = await github.read_commit_parents(ref.repo, snapshot.head_sha)
        reviewers = await self.reviewers_at_base(github, ref.repo, snapshot.base_ref, repo_role)
        timeline, complete = await github.list_timeline(ref)
        after = (
            tuple(e for e in timeline if e.created_at >= latest.submitted_at)
            if latest is not None
            else ()
        )
        drop_paths = tuple(check.drop) if check is not None else ()
        tree = (
            await github.read_tree_recursive(ref.repo, facts_head)
            if facts_head is not None and drop_paths
            else ()
        )
        return GateDecisionFacts(
            gate=gate,
            item_id=item_id,
            superseded_id=await self.superseded_id(github, pin, ref.repo, item_id, facts_head),
            repo=f"{github.owner}/{ref.repo}",
            pull_request=ref.number,
            base_ref=snapshot.base_ref,
            head=snapshot.head_sha,
            gate_app=gate_app,
            reviews=reviews,
            re_attest=re_attest,
            head_parent=parents[0] if len(parents) == 1 else snapshot.head_sha,
            facts_check=check,
            reviewers=reviewers,
            changed=await github.list_changed_files(ref),
            drop=symlink_flags(tree, drop_paths),
            adr_dir=await self._adr_dir(github, pin, ref.repo, snapshot.base_ref),
            labels=snapshot.labels,
            upstream=None,
            sign_entry=sign_entry_of(steps),
            pushes_after_approve=PushScan(events=after, complete=complete),
        )

    def _gate_review(self, review: PullReview, gate_app: str) -> GateReview:
        record: AttestRecord | None = None
        mine = review.reviewer.casefold() == gate_app.casefold()
        if mine and review.state is ReviewStateType.APPROVED:
            parsed = read_approve_record(review.body)
            record = parsed if isinstance(parsed, AttestRecord) else None
        return GateReview(
            review_id=review.review_id,
            reviewer=review.reviewer,
            state=review.state,
            commit_id=review.commit_id,
            submitted_at=review.submitted_at,
            attestation=record,
        )

    async def _run_scripts(
        self,
        github: GateGitHubClient,
        pin: PinnedContract,
        ref: PullRequestRef,
        gate: str,
        item_id: str,
        head: str,
        facts_head: str,
    ) -> tuple[CheckResult | None, AttestRecord | None]:
        """check.py at the facts head and attest.py on H', both on one clean checkout of H'. A
        run that cannot start, exits unexpectedly or is not what was asked gives None."""
        node = pin.workflow.nodes.get(gate)
        tree = await self._pin_trees.pin_tree()
        if node is None or node.validator is None or tree.commit != pin.commit:
            return None, None
        expected = CheckExpectation(
            node=gate,
            id=item_id,
            kind=node.type.value,
            validator=node.validator,
            outcomes=frozenset(node.outcomes),
        )
        token = await github.installation_token()
        check: CheckResult | None = None
        record: AttestRecord | None = None
        try:
            async with self._checkouts.at(
                github.owner, ref.repo, head, (facts_head,), token
            ) as desk:
                try:
                    check = trusted_check(
                        await self._scripts.check(tree, gate, item_id, desk, facts_head), expected
                    )
                except (PinScriptRefusedError, PinScriptsError):
                    check = None
                try:
                    record = attest_record(
                        await self._scripts.attest(
                            tree, gate, item_id, desk, ref.number, facts_head,
                            mandate_profile(pin.contract), (), token,
                        ),
                        gate, item_id, ref.number, facts_head,
                    )  # fmt: skip
                except (PinScriptRefusedError, PinScriptsError):
                    record = None
        except GateCheckoutError:
            return None, None
        return check, record

    async def reviewers_at_base(
        self, github: GateGitHubClient, repo: str, base: str, repo_role: str
    ) -> ReviewersAtBase:
        try:
            file = await github.read_repository_file(repo, REVIEWERS_PATH, base)
            entries = parse_reviewers(file.content, github.owner) if file.kind == "file" else ()
        except (GitHubError, ReviewersRefusal):
            entries = ()
        return ReviewersAtBase(entries=entries, read_from=base, repo_role=repo_role)

    async def superseded_id(
        self,
        github: GateGitHubClient,
        pin: PinnedContract,
        repo: str,
        item_id: str,
        facts_head: str | None,
    ) -> str | None:
        """The PRD's `supersedes` front matter at the facts head (content of the pull request,
        bound later to the decision), or None."""
        if facts_head is None:
            return None
        for artifact in pin.contract.artifacts.values():
            if artifact.supersedes_field is None:
                continue
            try:
                file = await github.read_repository_file(
                    repo, artifact.path.replace("{id}", item_id), facts_head
                )
            except GitHubError:
                return None
            return front_matter_field(
                file.content.decode("utf-8", errors="replace"), artifact.supersedes_field
            )
        return None

    async def _adr_dir(
        self, github: GateGitHubClient, pin: PinnedContract, repo: str, base: str
    ) -> str | None:
        """The ADR directory of the repo's profile at the base branch, or None (design 3.5)."""
        try:
            file = await github.read_repository_file(repo, PROFILE_PATH, base)
        except GitHubError:
            return None
        for line in file.content.decode("utf-8", errors="replace").splitlines():
            if line.startswith("profile:"):
                return profile_adr_dir(pin, line.split(":", 1)[1].strip() or None)
        return None


def _latest_gate_approve(reviews: Sequence[GateReview], gate_app: str) -> GateReview | None:
    own = [r for r in reviews if r.reviewer.casefold() == gate_app.casefold()]
    counted = [r for r in own if r.state in {ReviewStateType.APPROVED, ReviewStateType.DISMISSED}]
    if not counted:
        return None
    latest = max(counted, key=lambda r: r.review_id)
    return latest if latest.attestation is not None else None
