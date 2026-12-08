"""Signs a gate as Mandate's gate App, then merges (design w2-rc7-agent-org 5.4,
w2-r6b-gate-wiring 3.4).

`sign` runs the steps in order and writes one ledger entry per step, so a restart resumes from
what the ledger and GitHub's timeline show, never from memory: facts at H, refusals, the drop
commit H', a re-check, attest.py on H', the once-keyed `signing` entry, the Approve, its read-back,
the labels, and the full check on H'. If the full check fails Mandate takes back only its own new
Approve. A dismissal is final: a head that was dismissed, or whose gate App reviews are not
Mandate's one Approve, is never signed again; a person is told and only a new head is signed.
`merge` re-reads the head, `hold` and the check and merges with the sha pinned to H', or refuses.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.gate_decision_check_service import (
    GateDecisionCheckService,
    GitHubGateClient,
)
from src.business_services.gates.gate_facts_reader import (
    GateFactsReader,
    PinTreeProvider,
    symlink_flags,
)
from src.business_services.gates.gate_item_service import GateItemService
from src.business_services.lane.forge_service import ForgeService
from src.business_services.lane.pin_scripts import PinScripts, PinScriptsError
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.gates.approve_body_rules import approve_body
from src.engine.gates.gate_sign_rules import (
    advance_key,
    anchor_for,
    body_digest,
    closed_refusal,
    current_epoch,
    decision_refusals,
    drop_commit_failure,
    hand_dismissed_review,
    resume_claim_key,
    resume_point,
    sign_resume_action,
    signing_key,
)
from src.engine.gates.merge_gate_rules import (
    attestation_differences,
    drop_commit_refusals,
    drop_refusals,
    labels_after_signing,
    mandate_profile,
    merge_gate_decider,
    sign_refusals,
)
from src.engine.gates.merge_rules import gate_decision_role, gate_decision_view, own_new_approves
from src.engine.gates.reviewers_rules import author_set
from src.engine.lane.pin_script_rules import PinScriptRefusedError, attest_record, trusted_check
from src.infra_services.gate_checkout_service import GateCheckoutError, GateCheckoutService
from src.infra_services.github_app_service import GitHubError
from src.models.contract_models import PinnedContract
from src.models.gate_models import PullRequestRef
from src.models.gate_sign_models import (
    GateStep,
    GateStepType,
    MergeOutcome,
    MergeOutcomeType,
    ResumeType,
    SignActionType,
    SignOutcome,
    SignOutcomeType,
)
from src.models.kernel_models import VersionStamp
from src.models.lane_models import LaneState
from src.models.merge_gate_models import (
    DiffEntry,
    DropCommit,
    DropScope,
    SignCandidate,
)
from src.models.pin_script_models import AttestRecord, CheckExpectation, CheckResult
from src.models.reviewers_models import Authorship
from src.models.signoff_models import GateDecisionStateType, PullRequestSnapshot

RESUME_SETTLE_SECONDS = 5.0
"""How long a run that resumes an interrupted sign waits before it posts, so a sign that is only
slow (not dead) shows its own Approve first."""


class SignGitHubClient(GitHubGateClient, Protocol):
    """What signing and merging need from GitHub, besides what the check reads."""

    async def approve_pull(self, ref: PullRequestRef, head_sha: str, body: str) -> None: ...

    async def merge_pull(self, ref: PullRequestRef, sha: str) -> str: ...

    async def dismiss_review(self, ref: PullRequestRef, review_id: int, message: str) -> None: ...

    async def add_label(self, ref: PullRequestRef, label: str) -> None: ...

    async def remove_label(self, ref: PullRequestRef, label: str) -> None: ...

    async def read_authorship(self, ref: PullRequestRef) -> Authorship: ...

    async def compare_commits(
        self, repo: str, base: str, head: str
    ) -> tuple[tuple[DiffEntry, ...], bool]: ...

    async def read_dismisser(self, ref: PullRequestRef, review_id: int) -> str | None: ...


@dataclass(frozen=True)
class GateSigning:
    """What a sign is asked to do. The decider's login, the authors and `superseded_id` are read
    from the pin, the ledger and the pull request, never taken from here."""

    pin: PinnedContract
    state: LaneState
    ref: PullRequestRef
    gate: str
    facts_head: str
    member: str
    """The hired member bound to the gate's decider role (the caller resolves it, one only)."""
    decider_model: str
    visit: int


class MergeGateService(BaseBusinessService):
    """Signs a gate and merges it."""

    @inject
    def __init__(
        self,
        scripts: PinScripts,
        pin_trees: PinTreeProvider,
        checkouts: GateCheckoutService,
        ledger: LedgerAppendService,
        forge: ForgeService,
        checks: GateDecisionCheckService,
        reader: GateFactsReader,
        items: GateItemService,
    ) -> None:
        super().__init__()
        self._scripts = scripts
        self._pin_trees = pin_trees
        self._checkouts = checkouts
        self._ledger = ledger
        self._forge = forge
        self._checks = checks
        self._reader = reader
        self._items = items

    async def sign(
        self, github: SignGitHubClient, request: GateSigning, stamp: VersionStamp
    ) -> SignOutcome:
        ref, gate = request.ref, request.gate
        snapshot = await github.read_pull_request(ref)
        steps = await self._ledger.gate_steps(ref.repo, ref.number, gate)
        if (closed := closed_refusal(steps, snapshot.head_sha)) is not None:
            return self._stopped(closed, notify=False)
        timeline, complete = await github.list_timeline(ref)
        resume = resume_point(steps, snapshot.head_sha, timeline, complete)
        # A push is read before a dismissal: GitHub dismisses a stale Approve on a push, and that
        # is a restart (automatic), not a person's hand dismissal (final).
        dismissed = hand_dismissed_review(resume, steps, snapshot.reviews)
        if dismissed is not None:
            who = await github.read_dismisser(ref, dismissed)
            entry = steps[-1] if steps else None
            head = next((s.head for s in reversed(steps) if s.step is GateStepType.SIGNED), None)
            await self._advance(
                github, request, steps, stamp, GateStepType.APPROVE_DISMISSED, head or (entry.head if entry else snapshot.head_sha),
                f"review {dismissed} dismissed by {who or 'someone'}",
            )  # fmt: skip
            return self._stopped(
                f"the gate App's Approve on {head} was dismissed by {who or 'someone'}; "
                "Mandate does not sign that head again, only a new head"
            )
        if resume.kind is ResumeType.RESTART:
            await self._advance(
                github,
                request,
                steps,
                stamp,
                GateStepType.RESTARTED,
                snapshot.head_sha,
                resume.reason,
            )
            steps = await self._ledger.gate_steps(ref.repo, ref.number, gate)
            resume = resume_point(steps, snapshot.head_sha, timeline, complete)
        after = resume.after if resume.kind is ResumeType.CONTINUE else None
        return await self._run(github, request, stamp, snapshot, steps, after)

    async def _run(
        self,
        github: SignGitHubClient,
        request: GateSigning,
        stamp: VersionStamp,
        snapshot: PullRequestSnapshot,
        steps: Sequence[GateStep],
        after: GateStepType | None,
    ) -> SignOutcome:
        ref, gate, facts_head = request.ref, request.gate, request.facts_head
        epoch = current_epoch(steps)
        head = snapshot.head_sha
        expected_drop: tuple[str, ...] | None = None
        if after is None:
            if head != facts_head and await github.read_commit_parents(ref.repo, head) != (
                facts_head,
            ):
                return _refused("the pull request's head is neither H nor the drop commit on H")
            refused = await self._first_steps(github, request, snapshot)
            if isinstance(refused, str):
                return _refused(refused)
            drop_paths, _ = refused
            expected_drop = drop_paths
            drop_head, drop_problem = await self._commit_drop(github, request, snapshot, drop_paths)
            if drop_head is None:
                return _refused(drop_problem)
            head = drop_head
            await self._record(github, request, stamp, GateStepType.DROP_COMMITTED, head, epoch)
            after = GateStepType.DROP_COMMITTED
        if after is GateStepType.DROP_COMMITTED:
            again = await self._check_at(github, request, facts_head, head)
            if isinstance(again, str):
                return _refused(again)
            if expected_drop is not None and tuple(again.drop) != expected_drop:
                return _refused("check.py's drop list changed between the two runs")
            record = await self._attest_twice(github, request, head)
            if isinstance(record, str):
                return _refused(record)
            body = approve_body(record, request.decider_model)
            digest = body_digest(body)
            first = await self._ledger.append_gate_step(
                self._step(request, GateStepType.SIGNING, head, epoch,
                           signing_key(ref.repo, ref.number, gate, head, epoch),
                           body_digest=digest),
                stamp,
            )  # fmt: skip
            if not first:
                return await self._resume_signing(github, request, stamp, head, epoch)
            return await self._post_and_finish(github, request, stamp, head, epoch, body)
        if after in (GateStepType.SIGNING, GateStepType.RESUMING):
            return await self._resume_signing(github, request, stamp, head, epoch)
        signed = [s for s in steps if s.step is GateStepType.SIGNED and s.head == head]
        if not signed or signed[-1].review_id is None:
            return _refused("the ledger holds no sign entry to go on from")
        return await self._finish(github, request, stamp, head, epoch, signed[-1].review_id)

    async def _first_steps(
        self, github: SignGitHubClient, request: GateSigning, snapshot: PullRequestSnapshot
    ) -> tuple[tuple[str, ...], str | None] | str:
        """Steps 1 to 4: facts at H, refusals, the drop's own rules and the decider's decision.
        The reason, or (check.py's drop list, the superseded id)."""
        ref, pin = request.ref, request.pin
        checked = await self._check_at(github, request, request.facts_head, request.facts_head)
        if isinstance(checked, str):
            return checked
        decider = merge_gate_decider(pin.contract, request.gate)
        authorship = await github.read_authorship(ref)
        producers = await self._items.producers(request.state.work_item_id)
        people = author_set(authorship, producers)
        candidate = SignCandidate(
            is_draft=snapshot.is_draft,
            labels=snapshot.labels,
            authors=frozenset({str(i) for i in people.account_ids} | set(people.agent_ids)),
            decider=request.member,
        )
        problems = list(sign_refusals(pin.contract, candidate))
        if people.unresolved is not None:
            problems.append(people.unresolved)
        superseded = await self._reader.superseded_id(
            github, pin, ref.repo, request.state.initiative_id, request.facts_head
        )
        reviewers = await self._reader.reviewers_at_base(
            github, ref.repo, snapshot.base_ref, _source_role(pin, request.gate)
        )
        if not reviewers.entries:
            problems.append("REVIEWERS at the base branch has no readable lines")
        tree = await github.read_tree_recursive(ref.repo, request.facts_head)
        entries = symlink_flags(tree, checked.drop)
        problems += drop_refusals(
            pin,
            request.gate,
            DropScope(item_id=request.state.initiative_id, superseded_id=superseded),
            entries,
            reviewers,
        )
        decision = gate_decision_view(
            await self._ledger.latest_decision_record(
                request.member, gate_decision_role(request.gate, ref), request.facts_head
            )
        )
        problems += decision_refusals(decision, request.facts_head, superseded, checked.drop)
        if problems:
            return f"{request.gate} is not signed for {decider}: " + "; ".join(problems)
        return tuple(checked.drop), superseded

    async def _commit_drop(
        self,
        github: SignGitHubClient,
        request: GateSigning,
        snapshot: PullRequestSnapshot,
        drop: tuple[str, ...],
    ) -> tuple[str | None, str]:
        """Step 5: the forge commits the drop, giving H'; the commit is judged by its rules. H'
        (and an empty reason), or no head and the refusal."""
        state, ref = request.state, request.ref
        try:
            done = await self._forge.commit_drop(
                ref.repo, state.branch, snapshot.base_ref, state.work_item_id,
                state.initiative_id, request.gate, request.visit, drop,
            )  # fmt: skip
        except GitHubError as error:
            # The branch moved under the commit (another run's drop, or a push): nothing is signed.
            return None, drop_commit_failure(error.status, str(error))
        head = done.sha if done is not None else snapshot.head_sha
        parents = await github.read_commit_parents(ref.repo, head)
        changes, whole = await github.compare_commits(ref.repo, request.facts_head, head)
        now = await github.read_head_sha(ref)
        problems = drop_commit_refusals(
            DropCommit(
                pull_head=now,
                drop_head=head,
                drop_parent=parents[0] if len(parents) == 1 else head,
                facts_head=request.facts_head,
                changes=changes,
                complete=whole,
            ),
            drop,
        )
        if problems:
            return None, "the drop commit is refused: " + "; ".join(problems)
        return head, ""

    async def _run_check(
        self, github: SignGitHubClient, request: GateSigning, checkout_head: str, ref_at: str
    ) -> CheckResult | str:
        node = request.pin.workflow.nodes.get(request.gate)
        tree = await self._pin_trees.pin_tree()
        if node is None or node.validator is None or tree.commit != request.pin.commit:
            return "the gate's node or the pin tree is not the pinned one"
        expected = CheckExpectation(
            node=request.gate,
            id=request.state.initiative_id,
            kind=node.type.value,
            validator=node.validator,
            outcomes=frozenset(node.outcomes),
        )
        token = await github.installation_token()
        try:
            async with self._checkouts.at(
                github.owner, request.ref.repo, checkout_head, (request.facts_head,), token
            ) as desk:
                run = await self._scripts.check(
                    tree, request.gate, request.state.initiative_id, desk, ref_at
                )
            return trusted_check(run, expected)
        except (PinScriptRefusedError, PinScriptsError, GateCheckoutError) as error:
            return f"check.py could not be trusted: {error}"

    async def _check_at(
        self, github: SignGitHubClient, request: GateSigning, ref_at: str, checkout_head: str
    ) -> CheckResult | str:
        """check.py for the gate at `ref_at`; a FAIL, or a result that cannot be trusted, is the
        reason (no drop, nothing signed)."""
        result = await self._run_check(github, request, checkout_head, ref_at)
        if isinstance(result, str):
            return result
        if result.verdict.value != "PASS":
            return "check.py does not pass at the facts head: " + "; ".join(
                f.message for f in result.findings
            )
        return result

    async def _attest_twice(
        self, github: SignGitHubClient, request: GateSigning, head: str
    ) -> AttestRecord | str:
        """Step 7: attest.py on a clean checkout of H', run twice; the two must agree."""
        tree = await self._pin_trees.pin_tree()
        token = await github.installation_token()
        records: list[AttestRecord] = []
        try:
            async with self._checkouts.at(
                github.owner, request.ref.repo, head, (request.facts_head,), token
            ) as desk:
                for _ in range(2):
                    run = await self._scripts.attest(
                        tree, request.gate, request.state.initiative_id, desk,
                        request.ref.number, request.facts_head,
                        mandate_profile(request.pin.contract), (), token,
                    )  # fmt: skip
                    records.append(
                        attest_record(
                            run, request.gate, request.state.initiative_id,
                            request.ref.number, request.facts_head,
                        )
                    )  # fmt: skip
        except (PinScriptRefusedError, PinScriptsError, GateCheckoutError) as error:
            return f"attest.py could not be trusted: {error}"
        differences = attestation_differences(records[0], records[1])
        if differences or records[0].head != head:
            return "attest.py's two runs disagree or are not of H': " + "; ".join(differences)
        return records[0]

    async def _resume_signing(
        self,
        github: SignGitHubClient,
        request: GateSigning,
        stamp: VersionStamp,
        head: str,
        epoch: int,
    ) -> SignOutcome:
        """A `signing` entry exists for this head and epoch: an interrupted sign, or one that
        another run holds. Never a second post over a differing Approve (design 3.4 step 4)."""
        ref, gate = request.ref, request.gate
        steps = await self._ledger.gate_steps(ref.repo, ref.number, gate)
        mine = [
            s
            for s in steps
            if s.step is GateStepType.SIGNED and s.head == head and s.epoch == epoch
        ]
        if mine:
            return await self._finish(github, request, stamp, head, epoch, mine[-1].review_id)
        signing = [
            s
            for s in steps
            if s.step is GateStepType.SIGNING and s.head == head and s.epoch == epoch
        ]
        if not signing or signing[-1].body_digest is None:
            return _refused("the signing entry for this head is missing its digest")
        claims = sum(1 for s in steps if s.step is GateStepType.RESUMING and s.epoch == epoch)
        claimed = await self._ledger.append_gate_step(
            self._step(request, GateStepType.RESUMING, head, epoch,
                       resume_claim_key(ref.repo, ref.number, gate, head, epoch, claims + 1)),
            stamp,
        )  # fmt: skip
        if not claimed:
            return _refused("another run is resuming this sign")
        await asyncio.sleep(RESUME_SETTLE_SECONDS)
        reviews = (await github.read_pull_request(ref)).reviews
        action = sign_resume_action(
            reviews, await github.app_login(), head, signing[-1].body_digest
        )
        if action.kind is SignActionType.ABANDON:
            await self._advance(
                github, request, steps, stamp, GateStepType.SIGN_ABANDONED, head, action.reason
            )
            return self._stopped(
                f"the gate App's reviews on {head} are not Mandate's one Approve "
                f"({action.reason}); Mandate does not sign that head again, only a new head"
            )
        if action.kind is SignActionType.ADOPT:
            return await self._finish(github, request, stamp, head, epoch, action.review_id)
        record = await self._attest_twice(github, request, head)
        if isinstance(record, str):
            return _refused(record)
        return await self._post_and_finish(
            github, request, stamp, head, epoch, approve_body(record, request.decider_model)
        )

    async def _post_and_finish(
        self,
        github: SignGitHubClient,
        request: GateSigning,
        stamp: VersionStamp,
        head: str,
        epoch: int,
        body: str,
    ) -> SignOutcome:
        before = frozenset(
            r.review_id for r in (await github.read_pull_request(request.ref)).reviews
        )
        await github.approve_pull(request.ref, head, body)
        return await self._finish(
            github, request, stamp, head, epoch, None, before, body_digest(body)
        )

    async def _finish(
        self,
        github: SignGitHubClient,
        request: GateSigning,
        stamp: VersionStamp,
        head: str,
        epoch: int,
        review_id: int | None,
        before: frozenset[int] = frozenset(),
        digest: str | None = None,
    ) -> SignOutcome:
        """Step 8: read the Approve back (the App's own, on H', matched by body digest), write the
        sign entry, apply the labels, and run the full check; take back only its own Approve if the
        check fails."""
        ref, gate = request.ref, request.gate
        snapshot = await github.read_pull_request(ref)
        app = await github.app_login()
        if review_id is None:
            fresh = [
                r for r in snapshot.reviews
                if r.review_id not in before and r.reviewer.casefold() == app.casefold()
                and r.commit_id == head and r.state.value == "APPROVED"
                and (digest is None or body_digest(r.body) == digest)
            ]  # fmt: skip
            if len(fresh) != 1:
                return _refused("the Approve could not be read back as exactly one on H'")
            review_id, submitted = fresh[0].review_id, fresh[0].submitted_at
            await self._record(
                github, request, stamp, GateStepType.SIGNED, head, epoch,
                review_id=review_id, ceiling=submitted,
            )  # fmt: skip
        known = {r.review_id for r in snapshot.reviews}
        if review_id not in known:
            return _refused("the recorded Approve is not on the pull request")
        change = labels_after_signing(request.pin.contract, gate, snapshot.labels)
        if isinstance(change, str):
            return await self._retract(
                github, request, stamp, snapshot, head, epoch, change, before
            )
        added: list[str] = []
        for label in change.add:
            await github.add_label(ref, label)
            added.append(label)
        for label in change.remove:
            await github.remove_label(ref, label)
        outcome = await self._checks.evaluate_and_post(github, ref, stamp)
        if outcome.state is not GateDecisionStateType.SUCCESS:
            for label in added:
                await github.remove_label(ref, label)
            return await self._retract(
                github, request, stamp, snapshot, head, epoch, outcome.reason, before
            )
        return SignOutcome(
            kind=SignOutcomeType.SIGNED, reason=outcome.reason, head=head, review_id=review_id
        )

    async def _retract(
        self,
        github: SignGitHubClient,
        request: GateSigning,
        stamp: VersionStamp,
        snapshot: PullRequestSnapshot,
        head: str,
        epoch: int,
        reason: str,
        before: frozenset[int],
    ) -> SignOutcome:
        """The full check failed after signing: dismiss only Mandate's own new Approve, and advance
        the epoch so the same head can be signed again."""
        now = await github.read_pull_request(request.ref)
        problems: list[str] = []
        for review_id in own_new_approves(now, await github.app_login(), before):
            try:
                await github.dismiss_review(request.ref, review_id, f"Mandate: {reason}")
            except GitHubError as error:
                problems.append(f"dismiss {review_id} ({error})")
        steps = await self._ledger.gate_steps(request.ref.repo, request.ref.number, request.gate)
        await self._advance(
            github, request, steps, stamp, GateStepType.APPROVE_RETRACTED, head, reason
        )
        text = reason + ("; taking back failed: " + "; ".join(problems) if problems else "")
        return SignOutcome(kind=SignOutcomeType.CHECK_FAILED, reason=text, head=head)

    async def merge(
        self, github: SignGitHubClient, request: GateSigning, head: str, stamp: VersionStamp
    ) -> MergeOutcome:
        """Step 9: the head must still be H', no `hold`, and the check green on it; merge with the
        sha pinned to H'. Anything else merges nothing."""
        snapshot = await github.read_pull_request(request.ref)
        hold = request.pin.contract.derived_labels.hold
        if snapshot.head_sha != head:
            return MergeOutcome(kind=MergeOutcomeType.REFUSED, reason="the head is no longer H'")
        if hold in snapshot.labels:
            return MergeOutcome(
                kind=MergeOutcomeType.REFUSED, reason=f"the pull request carries {hold}"
            )
        outcome = await self._checks.evaluate_and_post(github, request.ref, stamp)
        if outcome.state is not GateDecisionStateType.SUCCESS or outcome.head_sha != head:
            return MergeOutcome(kind=MergeOutcomeType.REFUSED, reason=outcome.reason)
        try:
            merged = await github.merge_pull(request.ref, head)
        except GitHubError as error:
            self.logger.error("merge refused", repo=request.ref.repo, number=request.ref.number)
            return MergeOutcome(
                kind=MergeOutcomeType.MERGE_REFUSED,
                reason=f"GitHub refused the merge pinned to {head}: {error}",
            )
        return MergeOutcome(
            kind=MergeOutcomeType.MERGED, reason=f"merged at {head}", merge_commit=merged
        )

    def _step(
        self,
        request: GateSigning,
        step: GateStepType,
        head: str,
        epoch: int,
        once_key: str | None,
        *,
        review_id: int | None = None,
        body_digest: str | None = None,
        anchor: tuple[int, datetime] | None = None,
        detail: str = "",
    ) -> GateStep:
        anchor_id, anchor_at = anchor if anchor is not None else (0, None)
        return GateStep(
            repo=request.ref.repo, pull_request=request.ref.number, gate=request.gate,
            step=step, head=head, epoch=epoch, once_key=once_key, review_id=review_id,
            body_digest=body_digest, anchor_id=anchor_id, anchor_at=anchor_at, detail=detail,
        )  # fmt: skip

    async def _record(
        self,
        github: SignGitHubClient,
        request: GateSigning,
        stamp: VersionStamp,
        step: GateStepType,
        head: str,
        epoch: int,
        review_id: int | None = None,
        ceiling: datetime | None = None,
    ) -> None:
        """Append a step with the GitHub-timed anchor of what the timeline shows now."""
        events, _ = await github.list_timeline(request.ref)
        created = await github.read_pull_created_at(request.ref)
        anchor = anchor_for(events, created, ceiling)
        await self._ledger.append_gate_step(
            self._step(request, step, head, epoch, None, review_id=review_id, anchor=anchor), stamp
        )

    async def _advance(
        self,
        github: SignGitHubClient,
        request: GateSigning,
        steps: Sequence[GateStep],
        stamp: VersionStamp,
        step: GateStepType,
        head: str,
        detail: str,
    ) -> None:
        """Advance the epoch out of the current one, once-keyed on the epoch it closes. A run that
        loses the key re-reads and joins the next epoch; it writes no second advance."""
        epoch = current_epoch(steps)
        events, _ = await github.list_timeline(request.ref)
        created = await github.read_pull_created_at(request.ref)
        await self._ledger.append_gate_step(
            self._step(
                request, step, head, epoch,
                advance_key(request.ref.repo, request.ref.number, request.gate, epoch),
                anchor=anchor_for(events, created, None), detail=detail,
            ),
            stamp,
        )  # fmt: skip

    def _stopped(self, notice: str, notify: bool = True) -> SignOutcome:
        """The head is closed: a person is told once, by the run that closed it."""
        return SignOutcome(
            kind=SignOutcomeType.STOPPED_FOR_PERSON,
            reason=notice,
            notice=notice if notify else None,
        )

    async def check_facts(
        self, github: SignGitHubClient, request: GateSigning
    ) -> CheckResult | str:
        """check.py at the facts head: what the decider is shown, or why the gate cannot go on."""
        return await self._check_at(github, request, request.facts_head, request.facts_head)

    async def decider_input(self, github: SignGitHubClient, request: GateSigning) -> str | None:
        """The `superseded_id` the decider will be shown (the PRD's own front matter at H)."""
        return await self._reader.superseded_id(
            github, request.pin, request.ref.repo, request.state.initiative_id, request.facts_head
        )


def _refused(reason: str) -> SignOutcome:
    return SignOutcome(kind=SignOutcomeType.REFUSED, reason=reason)


def _source_role(pin: PinnedContract, gate: str) -> str:
    merge_gate = pin.contract.merge_gates[gate]
    return merge_gate.merge.partition("-into-")[0]
