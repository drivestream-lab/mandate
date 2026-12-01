"""Posts the required check mandate/gate-decision on a pull request's head.

Success only when the signoff matches the head (label, attested Approve, ready), the pull
request merges into the gate's own branch, no other open pull request into a governed branch
has this commit as its head, the signer holds the gate at its rung and the signer's decision
is in the ledger. Anything else posts failure with the reason. Once the head is known, an
error of any kind posts failure on that head rather than leaving an earlier answer standing.
For a wave gate the check also needs run-signed evidence for that exact head (the caller
supplies what the evidence must match). A head that moved after signoff, or an upstream pull request that changed after it, voids the
signoff in the ledger (the revised and stale labels only show it), and a recorded no on a linked
artifact fails the next merge downstream of it. After success the signoff is read again, and a signoff that no longer holds is answered with
failure. What to post is decided by the pure rules in src/engine/gates; this service reads
and posts. A pull request that cannot be read at all is logged and raised.

recheck_open_gates runs the same evaluation over every open pull request into a governed
branch, so a retarget, a reopened pull request or a shared head is answered with failure
without waiting for the pull request's own events. It is called on a schedule by the workflow
that runs Mandate's polling; nothing schedules it yet.
"""

from collections.abc import Mapping, Sequence
from typing import NamedTuple, Protocol
from uuid import UUID

from injector import NoInject, inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.artifact_digest_reading import TreeReader, recompute_digests
from src.business_services.gates.reviewers_service import ReviewersClient, ReviewersService
from src.business_services.gates.signoff_service import PullRequestReader, SignoffService
from src.business_services.gates.signoff_voiding_service import (
    SignoffVoidingService,
)
from src.engine.gates.digest_rules import digest_mismatch
from src.engine.gates.voiding_rules import (
    attested_upstream_heads,
    changed_upstreams,
    stale_failure_reason,
)
from src.engine.gates.reviewers_rules import unwired_failure
from src.engine.gates.gate_decision_rules import (
    digests_failure,
    upstream_not_linked,
    failure,
    failure_after_fault,
    readiness_not_wired,
    ambiguous_gate,
    choose_rule,
    evidence_failure,
    wave_without_evidence,
    evidence_repository_failure,
    with_evidence,
    more_than_one_gate_label,
    not_recorded_for_recheck,
    outcome_after_recording,
    refusal_for,
    sharing_pulls,
    sharing_reason,
    withdrawal_after_fault,
    withdrawal_for,
)
from src.exceptions.app_exceptions import BaseAppException
from src.logging import get_logger
from src.models.evidence_models import (
    EvidenceRefusal,
    EvidenceTarget,
    VerifiedEvidence,
    WaveEvidenceSpec,
)
from src.models.gate_models import PullRequestRef
from src.models.kernel_models import VersionStamp
from src.models.reviewers_models import EnforcementProfileType, ReviewersProgramme
from src.models.signoff_models import (
    GOVERNED_BRANCHES,
    EscalationNote,
    GateDecisionOutcome,
    GateDecisionStateType,
    ArtifactLink,
    Attestation,
    DecisionLink,
    GateRule,
    OpenPull,
    PullRequestSnapshot,
    RecheckReport,
    SignoffReading,
    UpstreamHead,
)

logger = get_logger()

_NO_SIGNER_YET = ""


class EvidenceChecker(Protocol):
    """Accepts run-signed evidence for a commit or refuses it."""

    async def verify(self, target: EvidenceTarget) -> VerifiedEvidence: ...


class WaveEvidence(NamedTuple):
    """The gates that need evidence, by gate id, with what the caller fixed about each one's evidence
    (from the recorded spec signoff, never from the commit under test), and who checks it."""

    checker: EvidenceChecker
    specs: Mapping[str, WaveEvidenceSpec]
    owner: str


class ReadinessChecker(Protocol):
    """Says why a PRD version's readiness stage is not finished, or None when it is."""

    async def unfinished_reason(self, work_item_id: UUID, prd_version: str) -> str | None: ...


class ReadinessRequirement(NamedTuple):
    """What the PRD gate needs: the work item of each pull request (keyed `repo#number`, fixed by
    the caller from the ledger, never from the pull request) and the checker that says whether its
    readiness stage finished. The PRD version is the head the gate decides on."""

    checker: ReadinessChecker
    work_items: Mapping[str, UUID]


class SkeletonExemption(NamedTuple):
    """The walking skeleton's named exemption from readiness (it has no readiness stage): for one
    work item and its PRD pull request only. Using it is recorded in the ledger."""

    work_item_id: UUID
    pull: PullRequestRef
    issue_id: str
    work_item_digest: str


class _Scope(NamedTuple):
    """What an evaluation knows beyond the pull request: the gates, the links and the evidence."""

    rules: Sequence[GateRule]
    links: tuple[ArtifactLink, ...]
    decision_links: tuple[DecisionLink, ...]
    wave: WaveEvidence | None = None
    readiness: ReadinessRequirement | SkeletonExemption | None = None
    reviewers: ReviewersProgramme | None = None


class GitHubGateClient(PullRequestReader, ReviewersClient, TreeReader, Protocol):
    """What the check needs from GitHub."""

    async def read_head_sha(self, ref: PullRequestRef) -> str: ...

    async def list_open_pulls(self, repo: str, base: str) -> tuple[OpenPull, ...]: ...

    async def post_gate_decision(
        self, repo: str, head_sha: str, state: GateDecisionStateType, description: str
    ) -> None: ...


class GateUnreadableError(BaseAppException):
    """The pull request could not be read at all, so no head exists to post a failure on."""

    def __init__(self, ref: PullRequestRef) -> None:
        super().__init__(
            code="GATE_PULL_REQUEST_UNREADABLE",
            message=f"{ref.repo}#{ref.number} could not be read; escalate",
            status_code=502,
        )


class GateDecisionCheckService(BaseBusinessService):
    """Evaluates gates on pull requests and posts the results."""

    @inject
    def __init__(
        self,
        signoffs: SignoffService,
        voiding: SignoffVoidingService,
        reviewers: ReviewersService | None = None,
        profile: NoInject[EnforcementProfileType] = EnforcementProfileType.MANDATE,
    ) -> None:
        super().__init__()
        self._profile = profile
        self._signoffs = signoffs
        self._voiding = voiding
        self._reviewers = reviewers

    @property
    def holds_reviewers(self) -> bool:
        """Whether a REVIEWERS service is wired; the start-up wiring check reads it."""
        return self._reviewers is not None

    @property
    def profile(self) -> EnforcementProfileType:
        return self._profile

    async def evaluate_and_post(
        self,
        github: GitHubGateClient,
        ref: PullRequestRef,
        rule: GateRule,
        stamp: VersionStamp,
        all_rules: Sequence[GateRule] = (),
        links: Sequence[ArtifactLink] = (),
        decision_links: Sequence[DecisionLink] = (),
        wave: WaveEvidence | None = None,
        readiness: ReadinessRequirement | SkeletonExemption | None = None,
        reviewers: ReviewersProgramme | None = None,
    ) -> GateDecisionOutcome:
        """Decide pass or fail by the rule, record the signoff, post on the head.

        `all_rules` are the gates configured for the repo; a pull request that carries the
        labels of two gates of its branch fails. `links` name the pull requests upstream of
        this one, and `decision_links` the artifacts whose recorded no fails this merge. For a
        gate named in `wave` the check also needs run-signed evidence for this exact head, read
        again on every evaluation, so a head that moved fails until its own evidence is there.
        REVIEWERS is read from develop and enforced on every evaluation; `reviewers` only adds
        what lets a hired role agent's recorded decision count at L2.
        """
        scope = _Scope(
            all_rules or (rule,), tuple(links), tuple(decision_links), wave, readiness, reviewers
        )
        return await self._evaluate(github, ref, rule, stamp, scope, True)

    async def preflight_failure(
        self,
        github: GitHubGateClient,
        ref: PullRequestRef,
        rule: GateRule,
        stamp: VersionStamp,
        all_rules: Sequence[GateRule] = (),
        links: Sequence[ArtifactLink] = (),
        decision_links: Sequence[DecisionLink] = (),
        wave: WaveEvidence | None = None,
        readiness: ReadinessRequirement | SkeletonExemption | None = None,
        reviewers: ReviewersProgramme | None = None,
        attestation: Attestation | None = None,
    ) -> str | None:
        """The reason a condition that does not depend on the signoff fails, or None.

        Asked by Mandate before it signs, so a gate that cannot pass is not labelled, approved
        or marked ready. It covers: more than one gate label, a commit shared with another open
        pull request, a missing upstream link, a linked upstream changed since the attestation
        Mandate is about to sign (when given), a recorded no on a linked artifact, readiness,
        REVIEWERS as far as it can be judged without the signer, and wave evidence. It reads and
        judges only: it posts and records nothing, and it never replaces the full check. What
        depends on the signer (authorship, digests, an edited attestation, a REVIEWERS no only the
        full check records) is left to the full check; MergeService takes back what it applied
        when that fails. Any fault is a failure.
        """
        scope = _Scope(
            all_rules or (rule,), tuple(links), tuple(decision_links), wave, readiness, reviewers
        )
        try:
            snapshot = await github.read_pull_request(ref)
            head = snapshot.head_sha
            if more_than_one_gate_label(snapshot.labels, snapshot.base_ref, scope.rules):
                return ambiguous_gate(head).reason
            if rule.upstream is not None and not any(link.downstream == ref for link in links):
                return upstream_not_linked(head, rule).reason
            candidates: list[OpenPull] = []
            for branch in sorted(GOVERNED_BRANCHES):
                candidates += await github.list_open_pulls(ref.repo, branch)
            sharing = sharing_pulls(candidates, head, ref)
            if sharing:
                return sharing_reason(sharing)
            if attestation is not None:
                now = [
                    UpstreamHead(
                        owner=snapshot.owner,
                        upstream=link.upstream,
                        head_sha=await github.read_head_sha(link.upstream),
                    )
                    for link in links
                    if link.downstream == ref
                ]
                if changed_upstreams(attested_upstream_heads(attestation), now):
                    return stale_failure_reason(rule.stale_label)
            unresolved = await self._voiding.unresolved_no_failure(github, ref, decision_links)
            if unresolved is not None:
                return unresolved
            unfinished = await self.readiness_failure(
                readiness, ref, rule, head, stamp, may_record=False, dry=True
            )
            if unfinished is not None:
                return unfinished.reason
            # The signer is not known yet, so no review is the signer's; the full check judges that.
            held = (
                unwired_failure(self._profile)
                if self._reviewers is None
                else await self._reviewers.failure(
                    github, snapshot, rule, _NO_SIGNER_YET, reviewers, stamp, False
                )
            )
            if held is not None:
                return held
            refusal, _ = await self._wave_evidence(scope, ref, rule, head)
            return None if refusal is None else refusal.reason
        except Exception as error:  # fail closed: an unreadable condition is not a pass
            return f"the gate's conditions could not be checked before signing ({type(error).__name__})"

    async def post_refusal(
        self, github: GitHubGateClient, ref: PullRequestRef, head_sha: str, reason: str
    ) -> None:
        """Post failure with the reason on the head, so an earlier success on it is downgraded."""
        await self._post(github, ref, failure(head_sha, reason))

    async def _evaluate(
        self,
        github: GitHubGateClient,
        ref: PullRequestRef,
        rule: GateRule,
        stamp: VersionStamp,
        scope: _Scope,
        may_record: bool,
    ) -> GateDecisionOutcome:
        try:
            head = await github.read_head_sha(ref)
        except Exception as error:
            logger.error("pull request unreadable", repo=ref.repo, number=ref.number)
            raise GateUnreadableError(ref) from error
        try:
            outcome = await self._decide(github, ref, rule, stamp, scope, may_record)
        except Exception as error:  # any fault once the head is known fails the check
            return await self._post(github, ref, failure_after_fault(head, type(error).__name__))
        posted = await self._post(github, ref, outcome)
        if posted.state is not GateDecisionStateType.SUCCESS:
            return posted
        return await self._confirm_still_holds(github, ref, rule, posted, stamp, scope)

    async def recheck_open_gates(
        self,
        github: GitHubGateClient,
        repos: Sequence[str],
        rules: Sequence[GateRule],
        stamp: VersionStamp,
        links: Sequence[ArtifactLink] = (),
        decision_links: Sequence[DecisionLink] = (),
        wave: WaveEvidence | None = None,
        readiness: ReadinessRequirement | SkeletonExemption | None = None,
        reviewers: ReviewersProgramme | None = None,
    ) -> RecheckReport:
        """Re-evaluate every open pull request into a governed branch of these repos.

        A pull request that cannot be read, or a list that cannot be read, is logged as an
        error and returned as an escalation; the pass carries on with the rest.
        """
        outcomes: list[GateDecisionOutcome] = []
        escalations: list[EscalationNote] = []
        for repo in repos:
            for branch in sorted(GOVERNED_BRANCHES):
                try:
                    pulls = await github.list_open_pulls(repo, branch)
                except Exception as error:
                    note = EscalationNote(
                        repo=repo,
                        number=None,
                        reason=f"open pull requests into {branch} could not be listed "
                        f"({type(error).__name__})",
                    )
                    logger.error("escalation", repo=repo, reason=note.reason)
                    escalations.append(note)
                    continue
                for pull in pulls:
                    await self._recheck_one(
                        github,
                        pull,
                        _Scope(
                            tuple(rules),
                            tuple(links),
                            tuple(decision_links),
                            wave,
                            readiness,
                            reviewers,
                        ),
                        stamp,
                        outcomes,
                        escalations,
                    )
        return RecheckReport(outcomes=tuple(outcomes), escalations=tuple(escalations))

    async def _recheck_one(
        self,
        github: GitHubGateClient,
        pull: OpenPull,
        scope: _Scope,
        stamp: VersionStamp,
        outcomes: list[GateDecisionOutcome],
        escalations: list[EscalationNote],
    ) -> None:
        chosen = choose_rule(pull, scope.rules)
        try:
            if isinstance(chosen, GateDecisionOutcome):
                await github.post_gate_decision(
                    pull.ref.repo, pull.head_sha, chosen.state, chosen.reason
                )
                outcomes.append(chosen)
            else:
                # The re-check only downgrades or re-confirms: it never records a decision.
                outcomes.append(await self._evaluate(github, pull.ref, chosen, stamp, scope, False))
        except Exception as error:  # includes GateUnreadableError: a person must look
            note = EscalationNote(
                repo=pull.ref.repo,
                number=pull.ref.number,
                reason=f"the gate could not be re-evaluated ({type(error).__name__})",
            )
            logger.error(
                "escalation", repo=pull.ref.repo, number=pull.ref.number, reason=note.reason
            )
            escalations.append(note)

    async def _decide(
        self,
        github: GitHubGateClient,
        ref: PullRequestRef,
        rule: GateRule,
        stamp: VersionStamp,
        scope: _Scope,
        may_record: bool,
    ) -> GateDecisionOutcome:
        all_rules = scope.rules
        snapshot, assessment = await self._signoffs.read_signoff(github, ref, rule)
        head = snapshot.head_sha
        await self._signoffs.record_edited_approves(snapshot, rule, stamp)
        if more_than_one_gate_label(snapshot.labels, snapshot.base_ref, all_rules):
            return ambiguous_gate(head)
        candidates: list[OpenPull] = []
        for branch in sorted(GOVERNED_BRANCHES):
            candidates += await github.list_open_pulls(ref.repo, branch)
        refusal = refusal_for(head, assessment, sharing_pulls(candidates, head, ref))
        signoff = assessment.signoff
        if signoff is None:
            await self._voiding.void_superseded_signoff(github, snapshot, rule, stamp)
        if refusal is not None or signoff is None:
            return refusal or failure_after_fault(head, "NoSignoff")
        upstream_now = [
            UpstreamHead(
                owner=snapshot.owner,
                upstream=link.upstream,
                head_sha=await github.read_head_sha(link.upstream),
            )
            for link in scope.links
            if link.downstream == ref
        ]
        if rule.upstream is not None and not upstream_now:
            return upstream_not_linked(head, rule)
        stale: str | None = None
        for _ in range(len(snapshot.reviews) + 1):
            # Whichever signoff is about to be recorded has its digests recomputed first.
            unverified = await self._digest_failure(github, ref, head, signoff)
            if unverified is not None:
                return unverified
            if may_record:
                await self._signoffs.record_signoff(signoff, rule, stamp)
            elif not await self._signoffs.is_recorded(signoff, rule):
                return not_recorded_for_recheck(head, rule)
            if not await self._signoffs.is_recorded(signoff, rule):
                return outcome_after_recording(head, rule, signoff, False)
            edited = await self._signoffs.attestation_failure(signoff, rule, stamp, may_record)
            if edited is not None:
                return failure(head, edited)
            stale = await self._voiding.stale_failure(
                github, snapshot, signoff, rule, upstream_now, stamp
            )
            if stale is None:
                break
            # The stale void names this Approve; another holder's Approve may still stand.
            snapshot, assessment = await self._signoffs.read_signoff(github, ref, rule)
            if snapshot.head_sha != head or assessment.signoff is None:
                return failure(head, stale)
            signoff = assessment.signoff
        else:
            return failure(head, stale or failure_after_fault(head, "StaleLoop").reason)
        unresolved = await self._voiding.unresolved_no_failure(github, ref, scope.decision_links)
        if unresolved is not None:
            return failure(head, unresolved)
        unfinished = await self.readiness_failure(
            scope.readiness, ref, rule, head, stamp, may_record
        )
        if unfinished is not None:
            return unfinished
        held = await self._reviewers_failure(
            github, snapshot, rule, signoff, scope, stamp, may_record
        )
        if held is not None:
            return failure(head, held)
        passed = outcome_after_recording(head, rule, signoff, True)
        wave_refusal, verified = await self._wave_evidence(scope, ref, rule, head)
        if wave_refusal is not None:
            return wave_refusal
        await self._voiding.clear_labels(github, snapshot, rule)
        if verified is None:
            return passed
        return with_evidence(passed, verified.tests, verified.run_id, verified.run_attempt)

    async def _reviewers_failure(
        self,
        github: GitHubGateClient,
        snapshot: PullRequestSnapshot,
        rule: GateRule,
        signoff: SignoffReading,
        scope: _Scope,
        stamp: VersionStamp,
        may_record: bool,
    ) -> str | None:
        """The reason REVIEWERS fails this head, or None. Under the mandate profile a check built
        without the REVIEWERS service fails: REVIEWERS is never skipped."""
        if self._reviewers is None:
            return unwired_failure(self._profile)
        return await self._reviewers.failure(
            github, snapshot, rule, signoff.signer, scope.reviewers, stamp, may_record
        )

    async def _digest_failure(
        self, github: GitHubGateClient, ref: PullRequestRef, head: str, signoff: SignoffReading
    ) -> GateDecisionOutcome | None:
        """Failure unless every digest the signoff attests is the digest of its content at the
        attested head, read from the commit's tree."""
        attestation = signoff.attestation
        recomputed = await recompute_digests(
            github, ref.repo, attestation.head, attestation.artifact_paths
        )
        if isinstance(recomputed, str):
            return digests_failure(head, recomputed)
        mismatch = digest_mismatch(attestation.digests, recomputed)
        return None if mismatch is None else digests_failure(head, mismatch)

    async def readiness_failure(
        self,
        needed: ReadinessRequirement | SkeletonExemption | None,
        ref: PullRequestRef,
        rule: GateRule,
        head: str,
        stamp: VersionStamp,
        may_record: bool = True,
        dry: bool = False,
    ) -> GateDecisionOutcome | None:
        """For the PRD gate: failure unless the item's readiness stage finished for this head, or
        the walking skeleton's exemption names this very pull request (and is recorded). With
        neither, or with a pull request that has no known work item, the gate fails: there is no
        default."""
        if not rule.needs_readiness:
            return None
        if isinstance(needed, SkeletonExemption):
            if needed.pull != ref:
                return readiness_not_wired(head, rule)
            if not await self._signoffs.skeleton_pinned(needed.issue_id, needed.work_item_digest):
                return failure(head, "the exemption is not for the pinned walking skeleton item")
            if dry:
                pass  # asked before signing: the exemption is judged, never recorded
            elif may_record:
                await self._signoffs.record_readiness_exemption(needed.work_item_id, head, stamp)
            elif not await self._signoffs.readiness_exemption_recorded(needed.work_item_id, head):
                return failure(head, "the readiness exemption was not recorded for this head")
            return None
        if needed is None:
            return readiness_not_wired(head, rule)
        work_item = needed.work_items.get(f"{ref.repo}#{ref.number}")
        if work_item is None:
            return failure(head, f"{rule.gate.value} has no work item, so readiness is unknown")
        reason = await needed.checker.unfinished_reason(work_item, head)
        return None if reason is None else failure(head, reason)

    async def _wave_evidence(
        self, scope: _Scope, ref: PullRequestRef, rule: GateRule, head: str
    ) -> tuple[GateDecisionOutcome | None, VerifiedEvidence | None]:
        """For a wave gate: the failure to post, or the evidence accepted for this exact head.

        A refusal names its reason; any other fault propagates and fails the check on the head.
        """
        if scope.wave is None or rule.gate.value not in scope.wave.specs:
            if rule.needs_evidence:
                return wave_without_evidence(head, rule), None
            return None, None
        spec = scope.wave.specs[rule.gate.value]
        elsewhere = evidence_repository_failure(
            head, spec.repository, f"{scope.wave.owner}/{ref.repo}"
        )
        if elsewhere is not None:
            return elsewhere, None
        try:
            return None, await scope.wave.checker.verify(spec.target_for(head))
        except EvidenceRefusal as refusal:
            return evidence_failure(head, refusal.reason), None

    async def _confirm_still_holds(
        self,
        github: GitHubGateClient,
        ref: PullRequestRef,
        rule: GateRule,
        posted: GateDecisionOutcome,
        stamp: VersionStamp,
        scope: _Scope,
    ) -> GateDecisionOutcome:
        """Read the signoff and REVIEWERS again after posting success; withdraw the success if
        either no longer holds."""
        try:
            snapshot, assessment = await self._signoffs.read_signoff(github, ref, rule)
            withdrawal = withdrawal_for(posted, snapshot.head_sha, assessment)
            if withdrawal is None and assessment.signoff is not None:
                held = await self._reviewers_failure(
                    github, snapshot, rule, assessment.signoff, scope, stamp, False
                )
                if held is not None:
                    withdrawal = failure(snapshot.head_sha, held)
        except Exception as error:
            withdrawal = withdrawal_after_fault(posted, type(error).__name__)
        if withdrawal is None:
            return posted
        return await self._post(github, ref, withdrawal)

    async def _post(
        self, github: GitHubGateClient, ref: PullRequestRef, outcome: GateDecisionOutcome
    ) -> GateDecisionOutcome:
        await github.post_gate_decision(ref.repo, outcome.head_sha, outcome.state, outcome.reason)
        return outcome
