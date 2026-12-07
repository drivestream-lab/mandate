"""The prd gate at rung L2: readiness facts, the drop, the decision on the final head, the settle.

In this order, as the design fixes it: record the readiness facts on the head H1 (the papers are
still there); the forge App commits the drop (the readiness folder and any leftover candidates;
the promoted PRD stays), giving H2; the intent-decider decides on H2, with the stamp checked;
only then the decision is recorded as the deciding role's merge decision and `MergeService.settle`
signs with Mandate's own App and merges with the sha pinned. The decider holds no GitHub identity,
and the forge App, never Mandate's, authored every commit. A person's comment or the hold label is
read again before the decision and before the merge; either one stops it.
"""

import asyncio
from dataclasses import dataclass
from uuid import UUID
from datetime import UTC, datetime

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.artifact_digest_reading import recompute_digests
from src.business_services.gates.gate_decision_check_service import ReadinessRequirement
from src.business_services.lane.decision_service import DecisionService
from src.business_services.lane.forge_service import ForgeService
from src.business_services.lane.item_files import read_item_files
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.readiness.readiness_facts_service import ReadinessFactsService
from src.business_services.release.merge_service import MergeService, MergeStateType
from src.engine.gates.merge_rules import APPROVE_CHOICE, merge_decision_record
from src.engine.lane.decision_rules import ESCALATE, AllowedStamp
from src.engine.lane.lane_rules import BRIEF_INPUT, artifacts_present, brief_document
from src.engine.workflows.contract_rules import readiness_paths
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.models.assignment_watch_models import AssignmentWatchWiring
from src.models.contract_models import PinnedContract
from src.models.reviewers_models import ReviewersProgramme
from src.models.policy_models import GatePolicy, MergeApprovalType, MergePolicy
from src.models.gate_models import BriefOption
from src.models.gate_models import PullRequestRef
from src.models.kernel_models import VersionStamp
from src.models.lane_models import (
    DecisionContext,
    DecisionOutcomeType,
    HumanState,
    LaneState,
    NoticePosted,
    LaneFacts,
)
from src.models.ledger_models import RungType
from src.models.signoff_models import (
    Attestation,
    AttestationStamp,
    CONTRACT_VERSION,
    GateIdType,
    GateRule,
)

GATE_ID = GateIdType.PRD
SIGN = "sign"
HOLD_REASON = "a person stepped in or the item is held"


@dataclass(frozen=True)
class GateResult:
    """How the gate ended: merged, or the reason a person is needed (nothing is left half done)."""

    merged: bool
    reason: str
    head: str | None = None
    merge_commit: str | None = None
    hard: bool = False
    """True for a stop no person can fix by waiting: the rung is wrong (`left_to_merger`)."""
    awaiting_merge: bool = False
    """Signed and approved, left for a person to merge (merge policy `person`)."""


class PrdGateService(BaseBusinessService):
    """Walks the prd gate of one work item."""

    @inject
    def __init__(
        self,
        github: GitHubAppService,
        forge_github: GitHubForgeService,
        forge: ForgeService,
        decisions: DecisionService,
        facts: ReadinessFactsService,
        merges: MergeService,
        checks_ledger: LedgerAppendService,
        wiring: AssignmentWatchWiring,
    ) -> None:
        super().__init__()
        self._github = github
        self._forge_github = forge_github
        self._forge = forge
        self._decisions = decisions
        self._facts = facts
        self._merges = merges
        self._ledger = checks_ledger
        self._wiring = wiring

    async def run(
        self,
        pin: PinnedContract,
        state: LaneState,
        meta_repo: str,
        base: str,
        ctx: DecisionContext,
        notice: NoticePosted,
        stamp: VersionStamp,
        allowed: AllowedStamp,
        visit: int,
        gate: GatePolicy,
        merge: MergePolicy,
        brief: str | None = None,
        cap: int = 1,
    ) -> GateResult:
        if state.pr_number is None:
            return GateResult(False, "the gate has no pull request")
        ref = PullRequestRef(repo=meta_repo, number=state.pr_number)
        merged_by_person = await self._github.merged_commit(ref)
        if merged_by_person is not None:
            # The pull request was merged (by a person, under merge policy `person`).
            return GateResult(True, "merged by a person", None, merged_by_person)
        paths = readiness_paths(pin.contract, state.initiative_id, gate.promoted, gate.questions)
        head1 = await self._forge_github.read_branch_tip(meta_repo, state.branch)

        if (stop := await self._stopped(ctx, notice, ref)) is not None:
            return GateResult(False, stop)
        # The facts are the question record as the branch had it. A gate run again after an
        # earlier one dropped the readiness papers reads them from the commit before the drop.
        facts_at = head1
        if paths.questions_path not in await self._forge_github.read_tree_files(meta_repo, head1):
            before = await self._forge_github.commit_before_removal(
                meta_repo, state.branch, paths.questions_path
            )
            facts_at = before or head1
        recorded = await self._facts.record_facts(self._github, meta_repo, facts_at, paths, stamp)

        drop = (
            await self._forge.commit_drop(
                pin, meta_repo, state.branch, base, state.work_item_id, state.initiative_id,
                state.node, visit, gate.drops_at,
            )
            if gate.drops_at
            else None
        )  # fmt: skip
        head2 = drop.sha if drop is not None else head1
        files = await self._forge_github.read_tree_files(meta_repo, head2)
        facts = LaneFacts(
            node=state.node,
            committed_at=head2,
            artifacts=artifacts_present(pin.contract, state.initiative_id, files),
            visits=state.total_visits,
            visit_cap=cap,
        )
        # Until the pin's own validators judge this gate (W2-T7), sign is offered only with the
        # promoted PRD on the head and no blocking question unanswered, as sign-gate requires.
        signable = paths.prd_path in files and recorded.unanswered_blocking == 0
        options = (
            *((BriefOption(option_id=SIGN, description="Sign the gate", impact="The PR merges"),)
              if signable else ()),
            BriefOption(option_id=ESCALATE, description="Stop and hand this to a person",
                        impact="The item waits for a human"),
        )  # fmt: skip
        decide_ctx = ctx.model_copy(update={"head_sha": head2})
        if (stop := await self._stopped(decide_ctx, notice, ref)) is not None:
            return GateResult(False, stop, head2)
        outcome = await self._decisions.decide(
            decide_ctx, facts, options,
            f"Whether to sign the prd gate for {state.initiative_id} on {head2}",
            "Sign the PRD gate",
            stamp_check=True, allowed=allowed,
            inputs={
                **({BRIEF_INPUT: brief_document(brief)} if brief else {}),
                # The readiness papers as they were before the gate dropped them, so the decider
                # can check the challenger's findings; the head's own files on top.
                **await read_item_files(
                    self._forge_github, meta_repo, facts_at, state.initiative_id
                ),
                **await read_item_files(self._forge_github, meta_repo, head2, state.initiative_id),
            },
        )  # fmt: skip
        if outcome.kind is not DecisionOutcomeType.ACTED or outcome.option != SIGN or not signable:
            return GateResult(
                False, outcome.refusal or f"the decider chose {outcome.option}", head2
            )

        digests = await recompute_digests(self._github, meta_repo, head2, [paths.prd_path])
        if isinstance(digests, str):
            return GateResult(False, digests, head2)
        app_login = await self._github.app_login()
        qualified = f"{self._github.owner}/{meta_repo}"
        call_stamp = outcome.stamp
        if call_stamp is None:
            return GateResult(False, "the call carried no stamp", head2)
        attestation = Attestation(
            initiative=state.initiative_id,
            gate=GATE_ID.value,
            repo=qualified,
            pull_request=ref.number,
            head=head2,
            digests=digests,
            artifact_paths=(paths.prd_path,),
            upstream_heads=(),
            stamp=AttestationStamp(
                contract_version=CONTRACT_VERSION,
                skill=call_stamp.skill,
                skill_version=call_stamp.skill_version,
                profile=call_stamp.profile,
                kind=call_stamp.kind,
                repo=qualified,
                role=call_stamp.role,
                model=call_stamp.model,
            ),
        )
        rule = GateRule(
            gate=GATE_ID,
            branch=base,
            rung=RungType.L2,
            holders=frozenset({app_login}),
            artifact_paths=(paths.prd_path,),
            deciding_role=ctx.decider_agent_id,
        )
        if (stop := await self._stopped(decide_ctx, notice, ref)) is not None:
            return GateResult(False, stop, head2)
        await self._ledger.record_decision_once(
            merge_decision_record(rule, ref, attestation, APPROVE_CHOICE, datetime.now(UTC)),
            stamp,
            "the deciding role changed its decision",
        )
        # REVIEWERS on develop is always followed. The producers it compares the signer with are
        # the agents of the item's hops, read from the ledger (a decision issue is not a hop).
        reviewers = ReviewersProgramme(
            meta_repo=meta_repo,
            meta_commit=await self._forge_github.read_branch_tip(meta_repo, base),
            programme=state.programme,
            work_item_id=UUID(state.work_item_id),
            holders=self._wiring.holders,
        )
        if merge.approval is MergeApprovalType.WINDOW:
            # Policy: the gate's sign merges after a notice and the window, unless a person
            # comments on the item or holds it (the label on the item or the pull request).
            merge_ctx = decide_ctx.model_copy(update={"node": f"{decide_ctx.node}-merge"})
            posted = await self._decisions.post_notice(
                merge_ctx,
                f"Merging pull request #{ref.number} ({state.initiative_id}) on the gate's sign in "
                f"{merge.window_seconds}s unless you intervene: comment here, or put the hold "
                "label on this issue or the pull request.",
            )
            await asyncio.sleep(merge.window_seconds)
            if (stop := await self._stopped(merge_ctx, posted, ref)) is not None:
                return GateResult(False, stop, head2)
        settled = await self._merges.settle(
            self._github,
            ref,
            rule,
            stamp,
            readiness=ReadinessRequirement(self._facts, paths),
            reviewers=reviewers,
            merge=merge.approval is not MergeApprovalType.PERSON,
        )
        if settled.state is MergeStateType.MERGED:
            return GateResult(True, settled.reason, head2, settled.merge_commit)
        if settled.state is MergeStateType.SIGNED:
            url = f"https://github.com/{self._github.owner}/{meta_repo}/pull/{ref.number}"
            await self._decisions.post_notice(
                decide_ctx.model_copy(update={"node": f"{decide_ctx.node}-ready"}),
                f"Pull request [#{ref.number}]({url}) ({state.initiative_id}) is signed by the "
                f"{ctx.decider_role} and approved by Mandate's App; every check is green. It is "
                "ready for you to merge. The walk goes on when it is merged.",
            )
            return GateResult(
                False, f"ready for a person to merge #{ref.number}", head2, awaiting_merge=True
            )
        return GateResult(
            False,
            f"{settled.state.value}: {settled.reason}",
            head2,
            hard=settled.state is MergeStateType.LEFT_TO_MERGER,
        )

    async def _stopped(
        self, ctx: DecisionContext, notice: NoticePosted, ref: PullRequestRef
    ) -> str | None:
        snapshot = await self._github.read_pull_request(ref)
        state: HumanState = await self._decisions.human_state(
            ctx, notice, github_labels=snapshot.labels
        )
        return HOLD_REASON if state.human_commented or state.held else None

    def _github_owner(self) -> str:
        return self._github.owner
