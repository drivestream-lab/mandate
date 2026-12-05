"""Applies the signoff and merges where Mandate's App is the signer; leaves the merge to a person's
merger everywhere else.

At L0 and L1 Mandate never signs or merges: it only runs the check, and the merger the workflow
names merges once the check passes. At L2 and L3 the deciding role has signed in the ledger. Mandate first asks the conditions that
do not depend on the signoff (readiness, REVIEWERS, unresolved decisions, wave evidence); if one
fails it applies nothing and posts the failure on the head. If the full check fails after signing
(what depends on the signer), it takes back what it applied. Otherwise Mandate's App applies the signoff artifacts it can (the gate's label and an Approve carrying the
attestation; the pull request opened ready, as contract rc.4 and after has it, and a draft is
refused), runs the check, and only when it passes merges through the
merge API with the sha pinned to the head the check passed on. GitHub then refuses the merge
unless the head is still exactly that commit and its required check passes. A merge GitHub
refuses is reported, never retried or worked around.
"""

from collections.abc import Awaitable, Sequence
from enum import StrEnum
from typing import Protocol

from injector import inject
from pydantic import BaseModel, ConfigDict

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.gate_decision_check_service import (
    GateDecisionCheckService,
    GitHubGateClient,
    ReadinessRequirement,
    WaveEvidence,
)
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.gates.merge_rules import (
    LEFT_TO_MERGER,
    attestation_body,
    decided_attestation,
    mandate_merges,
    own_new_approves,
    merge_decision_role,
    signoff_problem,
    void_after_decision,
)
from src.engine.gates.voiding_rules import revised_roles, stale_roles
from src.infra_services.github_app_service import GitHubError
from src.models.gate_models import PullRequestRef
from src.models.kernel_models import VersionStamp
from src.models.reviewers_models import ReviewersProgramme
from src.models.signoff_models import (
    ArtifactLink,
    DecisionLink,
    GateDecisionOutcome,
    GateDecisionStateType,
    MANDATE_ACTOR,
    GateRule,
)


class MergeClient(GitHubGateClient, Protocol):
    """What applying a signoff and merging need from GitHub, besides the check's own calls."""

    async def approve_pull(self, ref: PullRequestRef, head_sha: str, body: str) -> None: ...

    async def merge_pull(self, ref: PullRequestRef, sha: str) -> str: ...

    async def app_login(self) -> str: ...

    async def dismiss_review(self, ref: PullRequestRef, review_id: int, message: str) -> None: ...


DRAFT_REFUSAL = (
    "the pull request is a draft; gate pull requests open ready and Mandate does not convert "
    'one (sign-gate: "Refuse if the pull request is still a draft")'
)


class MergeStateType(StrEnum):
    """What came of asking Mandate to settle a gate's merge."""

    MERGED = "merged"
    SIGNED = "signed"
    """Signed and approved by Mandate's App, every check green, and left for a person to merge."""
    LEFT_TO_MERGER = "left_to_merger"
    NOT_SIGNED = "not_signed"
    CHECK_FAILED = "check_failed"
    MERGE_REFUSED = "merge_refused"


class MergeOutcome(BaseModel):
    """The result: the state, why, the check's outcome when it ran, and the merge commit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    state: MergeStateType
    reason: str
    check: GateDecisionOutcome | None = None
    merge_commit: str | None = None


class MergeService(BaseBusinessService):
    """Settles a gate's merge by rung."""

    @inject
    def __init__(self, checks: GateDecisionCheckService, ledger: LedgerAppendService) -> None:
        super().__init__()
        self._checks = checks
        self._ledger = ledger

    async def settle(
        self,
        github: MergeClient,
        ref: PullRequestRef,
        rule: GateRule,
        stamp: VersionStamp,
        all_rules: Sequence[GateRule] = (),
        links: Sequence[ArtifactLink] = (),
        decision_links: Sequence[DecisionLink] = (),
        wave: WaveEvidence | None = None,
        readiness: ReadinessRequirement | None = None,
        reviewers: ReviewersProgramme | None = None,
        merge: bool = True,
    ) -> MergeOutcome:
        """Run the check and, at L2 and L3 only, sign as Mandate's App and merge.

        At L2 and L3 the deciding role's recorded approve for this repository, pull request, head
        and gate is read from the ledger and its attestation is what Mandate's App signs with;
        without that record, or with any other choice, nothing is applied.
        """
        if not mandate_merges(rule.rung):
            checked = await self._check(
                github,
                ref,
                rule,
                stamp,
                all_rules,
                links,
                decision_links,
                wave,
                readiness,
                reviewers,
            )
            return MergeOutcome(
                state=MergeStateType.LEFT_TO_MERGER, reason=LEFT_TO_MERGER, check=checked
            )
        if rule.deciding_role is None:
            return MergeOutcome(
                state=MergeStateType.NOT_SIGNED, reason="the gate names no deciding role"
            )
        snapshot = await github.read_pull_request(ref)
        record = await self._ledger.latest_decision_record(
            rule.deciding_role, merge_decision_role(rule, ref), snapshot.head_sha
        )
        attestation = decided_attestation(record)
        if isinstance(attestation, str) or record is None:
            return MergeOutcome(
                state=MergeStateType.NOT_SIGNED,
                reason=attestation if isinstance(attestation, str) else "no decision",
            )
        decided_at = await self._ledger.latest_decision_sequence(
            rule.deciding_role, merge_decision_role(rule, ref), snapshot.head_sha
        )
        voids = [
            await self._ledger.latest_decision_sequence(MANDATE_ACTOR, role, snapshot.head_sha)
            for role in (*revised_roles(rule), *stale_roles(rule))
        ]
        voided = void_after_decision(decided_at, voids) if decided_at is not None else "no decision"
        if voided is not None:
            return MergeOutcome(state=MergeStateType.NOT_SIGNED, reason=voided)
        if snapshot.is_draft:
            return MergeOutcome(
                state=MergeStateType.NOT_SIGNED,
                reason=DRAFT_REFUSAL,
            )
        problem = signoff_problem(snapshot, rule, attestation)
        if problem is not None:
            return MergeOutcome(state=MergeStateType.NOT_SIGNED, reason=problem)
        unmet = await self._checks.preflight_failure(
            github,
            ref,
            rule,
            stamp,
            all_rules,
            links,
            decision_links,
            wave,
            readiness,
            reviewers,
            attestation,
        )
        if unmet is not None:
            return await self._refused_before_signing(github, ref, snapshot.head_sha, unmet)
        added_label = rule.approved_label not in snapshot.labels
        if added_label:
            await github.add_label(ref, rule.approved_label)
        before = frozenset(review.review_id for review in snapshot.reviews)
        await github.approve_pull(ref, snapshot.head_sha, attestation_body(attestation))
        checked = await self._check(
            github, ref, rule, stamp, all_rules, links, decision_links, wave, readiness, reviewers
        )
        if checked.state is not GateDecisionStateType.SUCCESS:
            problems = await self._take_back(
                github, ref, rule, checked.head_sha, checked.reason, before, added_label
            )
            reason = checked.reason
            if problems:
                reason = f"{reason}; taking back what was applied failed: {'; '.join(problems)}"
            return MergeOutcome(state=MergeStateType.CHECK_FAILED, reason=reason, check=checked)
        if not merge:
            return MergeOutcome(
                state=MergeStateType.SIGNED,
                reason=f"signed at {checked.head_sha}; left for a person to merge",
                check=checked,
            )
        try:
            merged = await github.merge_pull(ref, checked.head_sha)
        except GitHubError as error:
            self.logger.error("merge refused", repo=ref.repo, number=ref.number, error=str(error))
            return MergeOutcome(
                state=MergeStateType.MERGE_REFUSED,
                reason=f"GitHub refused the merge pinned to {checked.head_sha}: {error}",
                check=checked,
            )
        return MergeOutcome(
            state=MergeStateType.MERGED,
            reason=f"merged at {checked.head_sha}",
            check=checked,
            merge_commit=merged,
        )

    async def _refused_before_signing(
        self, github: MergeClient, ref: PullRequestRef, head: str, reason: str
    ) -> MergeOutcome:
        """Nothing was applied; post the failure on the head so an earlier success is downgraded."""
        try:
            await self._checks.post_refusal(github, ref, head, reason)
        except Exception as error:  # the outcome stays check_failed; the fault is returned
            self.logger.error("refusal not posted", repo=ref.repo, number=ref.number)
            reason = f"{reason}; the failure could not be posted ({type(error).__name__})"
        return MergeOutcome(state=MergeStateType.CHECK_FAILED, reason=reason)

    async def _take_back(
        self,
        github: MergeClient,
        ref: PullRequestRef,
        rule: GateRule,
        head: str,
        reason: str,
        before: frozenset[int],
        added_label: bool,
    ) -> list[str]:
        """Undo what this attempt applied when the full check failed: the approved label it added,
        its own new Approve (dismissed, with the reason). Mandate never changes whether a pull request is a
        draft: gate pull requests open ready, and it neither marks one ready nor converts one to
        draft. Other reviewers' reviews and other gates' labels are never touched. Each step that fails is
        logged and returned; none changes the outcome."""
        problems: list[str] = []

        async def attempt(step: str, action: Awaitable[None]) -> None:
            try:
                await action
            except Exception as error:
                self.logger.error("rollback step failed", repo=ref.repo, step=step)
                problems.append(f"{step} ({type(error).__name__})")

        if added_label:
            await attempt("remove label", github.remove_label(ref, rule.approved_label))
        try:
            now = await github.read_pull_request(ref)
            own = own_new_approves(now, await github.app_login(), before)
        except Exception as error:
            self.logger.error("rollback step failed", repo=ref.repo, step="read reviews")
            problems.append(f"read reviews ({type(error).__name__})")
            own = ()
        for review_id in own:
            await attempt(
                "dismiss approve", github.dismiss_review(ref, review_id, f"Mandate: {reason}")
            )
        return problems

    async def _check(
        self,
        github: MergeClient,
        ref: PullRequestRef,
        rule: GateRule,
        stamp: VersionStamp,
        all_rules: Sequence[GateRule],
        links: Sequence[ArtifactLink],
        decision_links: Sequence[DecisionLink],
        wave: WaveEvidence | None,
        readiness: ReadinessRequirement | None,
        reviewers: ReviewersProgramme | None,
    ) -> GateDecisionOutcome:
        return await self._checks.evaluate_and_post(
            github, ref, rule, stamp, all_rules, links, decision_links, wave, readiness, reviewers
        )
