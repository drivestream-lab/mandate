"""The prd gate: the decision on the facts head H, the sign on H', the window, the merge.

In the order the design fixes (w2-rc7-agent-org 5.4): check.py at H judges the gate (a FAIL ends it
with no drop); the intent-decider member decides on H with check.py's drop list and the PRD's
`superseded_id` as shown; the decision is recorded once; `MergeGateService.sign` commits the one
drop (the forge App), re-checks, attests on H' and posts the gate App's Approve; the merge window
then runs, and `MergeGateService.merge` merges with the sha pinned to H'. A person's comment or the
hold label is read again before the decision and before the merge; either one stops it. The decider
holds no GitHub identity, and the forge App, never Mandate's gate App, authored every commit.
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.merge_gate_service import GateSigning, MergeGateService
from src.business_services.lane.decision_service import DecisionService
from src.business_services.lane.item_files import read_item_files
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.gates.merge_rules import APPROVE_CHOICE, gate_decision_record
from src.engine.lane.decision_rules import ESCALATE, AllowedStamp
from src.engine.lane.lane_rules import BRIEF_INPUT, artifacts_present, brief_document
from src.engine.workflows.contract_rules import readiness_paths
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.models.contract_models import PinnedContract
from src.models.gate_models import BriefOption, PullRequestRef
from src.models.gate_sign_models import MergeOutcomeType, SignOutcomeType
from src.models.kernel_models import VersionStamp
from src.models.lane_models import (
    DecisionContext,
    DecisionOutcomeType,
    HumanState,
    LaneFacts,
    LaneState,
    NoticePosted,
)
from src.models.policy_models import GatePolicy, MergeApprovalType, MergePolicy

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
    """True for a stop no person can fix by waiting."""
    awaiting_merge: bool = False
    """Signed and approved, left for a person to merge (merge policy `person`)."""


class PrdGateService(BaseBusinessService):
    """Walks the prd gate of one work item."""

    @inject
    def __init__(
        self,
        github: GitHubAppService,
        forge_github: GitHubForgeService,
        decisions: DecisionService,
        merges: MergeGateService,
        checks_ledger: LedgerAppendService,
    ) -> None:
        super().__init__()
        self._github = github
        self._forge_github = forge_github
        self._decisions = decisions
        self._merges = merges
        self._ledger = checks_ledger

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
        # The facts head H is the head the papers are on. A gate run again after a drop (the head
        # is then H') reads them from the commit before the drop.
        facts_at = head1
        if paths.questions_path not in await self._forge_github.read_tree_files(meta_repo, head1):
            before = await self._forge_github.commit_before_removal(
                meta_repo, state.branch, paths.questions_path
            )
            facts_at = before or head1
        request = GateSigning(
            pin=pin, state=state, ref=ref, gate=state.node,
            facts_head=facts_at, member=ctx.decider_agent_id, decider_model="", visit=visit,
        )  # fmt: skip
        checked = await self._merges.check_facts(self._github, request)
        if isinstance(checked, str):
            return GateResult(False, checked, facts_at)
        files = await self._forge_github.read_tree_files(meta_repo, facts_at)
        facts = LaneFacts(
            node=state.node,
            committed_at=facts_at,
            artifacts=artifacts_present(pin.contract, state.initiative_id, files),
            visits=state.total_visits,
            visit_cap=cap,
        )
        options = (
            BriefOption(option_id=SIGN, description="Sign the gate", impact="The PR merges"),
            BriefOption(option_id=ESCALATE, description="Stop and hand this to a person",
                        impact="The item waits for a human"),
        )  # fmt: skip
        decide_ctx = ctx.model_copy(update={"head_sha": facts_at})
        if (stop := await self._stopped(decide_ctx, notice, ref)) is not None:
            return GateResult(False, stop, facts_at)
        superseded = await self._merges.decider_input(self._github, request)
        outcome = await self._decisions.decide(
            decide_ctx, facts, options,
            f"Whether to sign the {request.gate} gate for {state.initiative_id} on {facts_at}",
            "Sign the PRD gate",
            stamp_check=True, allowed=allowed,
            inputs={
                **({BRIEF_INPUT: brief_document(brief)} if brief else {}),
                **await read_item_files(
                    self._forge_github, meta_repo, facts_at, state.initiative_id
                ),
            },
        )  # fmt: skip
        if outcome.kind is not DecisionOutcomeType.ACTED or outcome.option != SIGN:
            return GateResult(
                False, outcome.refusal or f"the decider chose {outcome.option}", facts_at
            )
        call_stamp = outcome.stamp
        if call_stamp is None:
            return GateResult(False, "the call carried no stamp", facts_at)
        if (stop := await self._stopped(decide_ctx, notice, ref)) is not None:
            return GateResult(False, stop, facts_at)
        await self._ledger.record_decision_once(
            gate_decision_record(
                request.gate, ref, facts_at, ctx.decider_agent_id, APPROVE_CHOICE,
                checked.accepted_risks, superseded, checked.drop, call_stamp.model,
                datetime.now(UTC),
            ),
            stamp,
            "the decider changed its decision",
        )  # fmt: skip
        request = GateSigning(
            pin=pin, state=state, ref=ref, gate=request.gate, facts_head=facts_at,
            member=ctx.decider_agent_id, decider_model=call_stamp.model, visit=visit,
        )  # fmt: skip
        signed = await self._merges.sign(self._github, request, stamp)
        if signed.kind is SignOutcomeType.STOPPED_FOR_PERSON:
            if signed.notice is not None:
                await self._decisions.post_notice(
                    decide_ctx.model_copy(update={"node": f"{decide_ctx.node}-closed"}),
                    signed.notice,
                )
            return GateResult(False, signed.reason, facts_at)
        if signed.kind is not SignOutcomeType.SIGNED or signed.head is None:
            return GateResult(False, f"{signed.kind.value}: {signed.reason}", facts_at)
        head = signed.head
        if merge.approval is MergeApprovalType.WINDOW:
            # Policy: the sign merges after a notice and the window, unless a person comments on
            # the item or holds it (the label on the item or the pull request).
            merge_ctx = decide_ctx.model_copy(update={"node": f"{decide_ctx.node}-merge"})
            posted = await self._decisions.post_notice(
                merge_ctx,
                f"Merging pull request #{ref.number} ({state.initiative_id}) in "
                f"{merge.window_seconds}s unless you intervene: comment here, or put the hold "
                "label on this issue or the pull request.",
            )
            await asyncio.sleep(merge.window_seconds)
            if (stop := await self._stopped(merge_ctx, posted, ref)) is not None:
                return GateResult(False, stop, head)
        if merge.approval is MergeApprovalType.PERSON:
            url = f"https://github.com/{self._github.owner}/{meta_repo}/pull/{ref.number}"
            await self._decisions.post_notice(
                decide_ctx.model_copy(update={"node": f"{decide_ctx.node}-ready"}),
                f"Pull request [#{ref.number}]({url}) ({state.initiative_id}) is signed by the "
                f"{ctx.decider_role} and approved by Mandate's App; every check is green. It is "
                "ready for you to merge. The walk goes on when it is merged.",
            )
            return GateResult(
                False, f"ready for a person to merge #{ref.number}", head, awaiting_merge=True
            )
        merged = await self._merges.merge(self._github, request, head, stamp)
        if merged.kind is MergeOutcomeType.MERGED:
            return GateResult(True, merged.reason, head, merged.merge_commit)
        return GateResult(False, f"{merged.kind.value}: {merged.reason}", head)

    async def _stopped(
        self, ctx: DecisionContext, notice: NoticePosted, ref: PullRequestRef
    ) -> str | None:
        snapshot = await self._github.read_pull_request(ref)
        state: HumanState = await self._decisions.human_state(
            ctx, notice, github_labels=snapshot.labels
        )
        return HOLD_REASON if state.human_commented or state.held else None
