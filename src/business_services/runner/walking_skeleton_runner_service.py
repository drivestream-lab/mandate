"""The steps of the walking skeleton: a toy PRD and a toy wave signed, verified and merged.

The work item is filed in Paperclip and read back from there for every step. For each of the two
gates (the PRD pull request on the meta repository, then the wave pull request on the service
repository) the steps are: open the gate (the deciding role's call is sealed in the ledger before
the brief is posted, and a call never goes on the pull request at an intent gate), check it
before any signoff (it must fail), record the deciding role's decision from its sealed call and
let Mandate's App apply the signoff and merge at the head the check passed on, then reveal the
call. The gates run at L2: the deciding role signs, Mandate's App applies. An L0 gate needs a
person, so a separate step shows that an App's Approve is refused there.

What the wave's evidence must match (the repository, caller workflow, test set, quarantine,
plugins and test-set digest) is read from the PRD the deciding role signed: the file at the
head of its recorded attestation, whose digest is the attested one. It is never read from the
commit under test. The decision entry of a wave records the mandate-verify commit the evidence
was trusted under.

Mandate decides nothing here: the choice recorded is the option in the deciding role's call, and
the rules that pass or fail a gate are the existing pure ones.
"""

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import yaml
from injector import NoInject, inject
from pydantic import ValidationError

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.artifact_digest_reading import recompute_digests
from src.business_services.gates.gate_decision_check_service import (
    GateDecisionCheckService,
    ReadinessChecker,
    ReadinessRequirement,
    SkeletonExemption,
    WaveEvidence,
)
from src.business_services.gates.gate_opening_service import GateOpeningService
from src.business_services.gates.sealed_call_service import (
    DecidingRoleCallSource,
    SealedCallService,
)
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.release.evidence_verification_service import (
    EvidenceVerificationService,
)
from src.business_services.release.merge_service import MergeService, MergeStateType
from src.business_services.release.unguarded_merge_sweep_service import (
    CheckpointExistsError,
    UnguardedMergeSweepService,
)
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.engine.gates.merge_rules import (
    APPROVE_CHOICE,
    REQUEST_CHANGES_CHOICE,
    attestation_body,
    decided_attestation,
    attestation_stamp,
    merge_decision_record,
    merge_decision_role,
)
from src.engine.gates.non_merge_rules import decision_role
from src.engine.gates.readiness_rules import (
    SKELETON_REFUSED_ROLE,
    SKELETON_ROLE,
    ReadinessChoiceType,
    SkeletonBinding,
    binding_evidence,
    binding_from,
    is_trusted_skeleton,
    is_walking_skeleton,
    readiness_choice,
    readiness_key,
)
from src.exceptions.app_exceptions import BaseAppException
from src.infra_services.attestation_service import AttestationService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.evidence_models import EvidenceRefusal, EvidenceTarget, VerifiedEvidence
from src.models.evidence_models import WaveEvidenceSpec
from src.models.gate_models import (
    BriefOption,
    GateBrief,
    GateClassType,
    PullRequestRef,
)
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import (
    DecisionOption,
    DecisionRecord,
    EvidenceReference,
    LedgerEntryType,
    RungType,
    SealedCallRecord,
)
from src.models.paperclip_models import NewIssue
from src.models.role_output_models import DecidingRoleCall
from src.models.signoff_models import (
    WORK_ITEM_PIN_ROLE,
    ArtifactLink,
    Attestation,
    AttestedUpstream,
    DecisionLink,
    GateRule,
    MANDATE_ACTOR,
)
from src.models.skeleton_models import TrustedSkeleton
from src.models.sweep_models import SweepConfig
from src.models.workflow_activity_models import (
    CheckedGate,
    GateOpened,
    GateSettled,
    L0Refusal,
    RecheckResult,
    SeedReport,
    SkeletonStageType,
    SkeletonWorkItem,
    SweepResult,
)
from src.models.signoff_models import (
    CONTRACT_VERSION,
    GOVERNED_BRANCHES,
    AttestationStamp,
    GateIdType,
)

VERIFIER_COMMIT_EVIDENCE = "mandate-verify-commit"
EVIDENCE_RUN_EVIDENCE = "evidence-run"
GATE_OPENED_ROLE = "skeleton-gate-opened"
UPSTREAM_HEAD_EVIDENCE = "upstream-head-at-open"
HEAD_MOVED = "head_moved"
EVIDENCE_BLOCK = re.compile(r"```wave-evidence\n(?P<body>.*?)\n```", re.DOTALL)
_EVIDENCE_ATTEMPTS = 3
_MOVED_SIGNER = "is now"
_STEP_WORKFLOW = "walking-skeleton/1"


@dataclass(frozen=True)
class SkeletonWiring:
    """What the skeleton is told besides its services: who the deciding role is asked through,
    the version stamp on every entry, and the owner of the repositories."""

    roles: DecidingRoleCallSource
    stamp: VersionStamp
    owner: str
    skeletons: Sequence[TrustedSkeleton] = ()
    """The programmes' walking skeletons, from deployed configuration only."""


class SkeletonError(BaseAppException):
    """A step cannot go on; the reason says why."""

    def __init__(self, detail: str) -> None:
        super().__init__(code="WALKING_SKELETON_STOPPED", message=detail, status_code=409)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _RecordingChecker:
    """Verifies evidence through the service and remembers what it accepted."""

    def __init__(self, service: EvidenceVerificationService) -> None:
        self._service = service
        self.accepted: VerifiedEvidence | None = None

    async def verify(self, target: EvidenceTarget) -> VerifiedEvidence:
        self.accepted = await self._service.verify(target)
        return self.accepted


class WalkingSkeletonRunnerService(BaseBusinessService):
    """Runs the skeleton's steps against real services."""

    @inject
    def __init__(
        self,
        paperclip: PaperclipService,
        github: GitHubAppService,
        postgres: PostgresService,
        ledger: LedgerAppendService,
        ledger_repository: LedgerRepository,
        sealed_calls: SealedCallService,
        opening: GateOpeningService,
        checks: GateDecisionCheckService,
        merges: MergeService,
        sweeps: UnguardedMergeSweepService,
        evidence: EvidenceVerificationService,
        attestations: AttestationService,
        wiring: NoInject[SkeletonWiring],
        readiness: NoInject[ReadinessChecker | None] = None,
    ) -> None:
        super().__init__()
        self._readiness = readiness
        self._paperclip = paperclip
        self._github = github
        self._postgres = postgres
        self._ledger = ledger
        self._ledger_repository = ledger_repository
        self._sealed_calls = sealed_calls
        self._opening = opening
        self._checks = checks
        self._merges = merges
        self._sweeps = sweeps
        self._evidence = evidence
        self._attestations = attestations
        self._wiring = wiring

    # The work item lives in Paperclip.

    async def file_work_item(self, item: SkeletonWorkItem) -> str:
        """File the work item as a Paperclip issue (its description is the item), pin the SHA-256
        of that description in the ledger, and return the issue id."""
        step = "file-work-item"
        run = await self._paperclip.open_run(str(item.work_item_id), step)
        issue = await self._paperclip.create_issue(
            run,
            str(item.work_item_id),
            step,
            NewIssue(
                title=f"{item.initiative} {item.work_item_id}: toy PRD and toy wave",
                description=item.model_dump_json(),
            ),
        )
        description = issue.description or ""
        if SkeletonWorkItem.model_validate_json(description) != item:
            raise SkeletonError("Paperclip did not keep the work item as filed")
        if is_trusted_skeleton(
            self._wiring.skeletons, self._programme_of(item), item.work_item_id, item.prd_pull
        ):
            await self._register_skeleton(item, _sha256(description))
        await self._ledger.record_decision_once(
            DecisionRecord(
                actor=MANDATE_ACTOR,
                role=WORK_ITEM_PIN_ROLE,
                rung=RungType.L2,
                options_offered=(DecisionOption(option_id="pinned", description="Pinned"),),
                choice="pinned",
                reasons=("the work item as filed in Paperclip",),
                evidence=(
                    EvidenceReference(
                        kind="work-item-digest",
                        reference=f"paperclip issue {issue.id}",
                        digest=_sha256(description),
                    ),
                ),
                target_version=issue.id,
                workflow_version=_STEP_WORKFLOW,
                model_version="mandate-rules",
                decided_at=datetime.now(UTC),
            ),
            self._wiring.stamp,
            "the work item was filed again",
        )
        return issue.id

    async def _item(self, issue_id: str) -> SkeletonWorkItem:
        """The work item, only if its description is still the one pinned when it was filed."""
        issue = await self._paperclip.get_issue(issue_id)
        description = issue.description or ""
        pinned = await self._ledger.latest_decision_record(
            MANDATE_ACTOR, WORK_ITEM_PIN_ROLE, issue_id
        )
        if pinned is None or [e.digest for e in pinned.evidence] != [_sha256(description)]:
            raise SkeletonError("the work item was edited after it was filed, or never pinned")
        try:
            return SkeletonWorkItem.model_validate_json(description)
        except ValidationError as error:
            raise SkeletonError("the work item in Paperclip cannot be read") from error

    # Gates, links and evidence built from the work item.

    async def _rule(self, item: SkeletonWorkItem, stage: SkeletonStageType) -> GateRule:
        holder = await self._github.app_login()
        return GateRule(
            gate=GateIdType.PRD if stage is SkeletonStageType.PRD else GateIdType.WAVE,
            branch="develop",
            rung=RungType.L2,
            holders=frozenset({holder}),
            artifact_paths=(
                (item.prd_path,) if stage is SkeletonStageType.PRD else tuple(item.wave_paths)
            ),
            deciding_role=item.deciding_role,
        )

    async def _rules(self, item: SkeletonWorkItem) -> tuple[GateRule, GateRule]:
        return (
            await self._rule(item, SkeletonStageType.PRD),
            await self._rule(item, SkeletonStageType.WAVE),
        )

    @staticmethod
    def _pull(item: SkeletonWorkItem, stage: SkeletonStageType) -> PullRequestRef:
        pull = item.prd_pull if stage is SkeletonStageType.PRD else item.wave_pull
        if pull is None:
            raise SkeletonError(f"the work item has no pull request for the {stage.value} stage")
        return pull

    async def _exemption(self, item: SkeletonWorkItem, issue_id: str) -> SkeletonExemption:
        """The skeleton has no readiness stage: its PRD gate is exempt, for this item's PRD pull
        request only. The check confirms the item is the one pinned in the ledger for this issue,
        and each use is recorded with the work item id."""
        return SkeletonExemption(
            work_item_id=item.work_item_id,
            pull=item.prd_pull,
            issue_id=issue_id,
            work_item_digest=_sha256((await self._paperclip.get_issue(issue_id)).description or ""),
        )

    async def _readiness_for(
        self, item: SkeletonWorkItem, issue_id: str
    ) -> ReadinessRequirement | SkeletonExemption | None:
        """What the PRD gate needs for this work item, for every evaluation of it (the check
        before a signoff, the settle, the re-check and the L0 probe). The walking skeleton's item
        has the named exemption. Any other item needs its readiness stage finished for the head
        the gate decides on, asked of the readiness service for exactly this item's PRD pull
        request; where no readiness service is wired the gate gets nothing and so fails."""
        choice = readiness_choice(
            await self._is_skeleton(item, issue_id), self._readiness is not None
        )
        if choice is ReadinessChoiceType.EXEMPTION:
            return await self._exemption(item, issue_id)
        if choice is ReadinessChoiceType.NOT_WIRED or self._readiness is None:
            return None
        return ReadinessRequirement(
            self._readiness, {readiness_key(item.prd_pull): item.work_item_id}
        )

    async def _skeleton_records(self, programme: str) -> list[DecisionRecord]:
        """The records that name this programme's skeleton, oldest first (the ledger's order)."""
        async with self._postgres.get_session() as session:
            entries = await self._ledger_repository.read_all(session)
        found = [
            DecisionRecord.model_validate(entry.payload)
            for entry in entries
            if entry.entry_type == LedgerEntryType.DECISION
        ]
        return [
            r
            for r in found
            if r.role == SKELETON_ROLE and r.target_version.startswith(f"{programme}:")
        ]

    async def _first_binding(self, programme: str) -> SkeletonBinding | None:
        records = await self._skeleton_records(programme)
        if not records:
            return None
        return binding_from((e.kind, e.reference) for e in records[0].evidence)

    async def is_walking_skeleton(self, issue_id: str) -> bool:
        """True when the work item filed under this issue is its programme's skeleton."""
        return await self._is_skeleton(await self._item(issue_id), issue_id)

    @staticmethod
    def _programme_of(item: SkeletonWorkItem) -> str | None:
        return None if item.programme is None else item.programme.programme

    async def _is_skeleton(self, item: SkeletonWorkItem, issue_id: str) -> bool:
        """True only for the item that deployed configuration names and the ledger's first record
        for the programme binds, at the digest and PRD pull request it bound."""
        programme = self._programme_of(item)
        if programme is None or not is_trusted_skeleton(
            self._wiring.skeletons, programme, item.work_item_id, item.prd_pull
        ):
            return False
        description = (await self._paperclip.get_issue(issue_id)).description or ""
        return is_walking_skeleton(
            await self._first_binding(programme),
            str(item.work_item_id),
            _sha256(description),
            readiness_key(item.prd_pull),
        )

    async def _register_skeleton(self, item: SkeletonWorkItem, digest: str) -> None:
        """Record that this trusted item is its programme's walking skeleton, bound to its digest
        and PRD pull request. The same item again changes nothing. When two items register at
        once the ledger's first record wins; the loser's refusal is recorded and it is refused."""
        programme = self._programme_of(item)
        if programme is None:
            return
        binding = SkeletonBinding(str(item.work_item_id), digest, readiness_key(item.prd_pull))
        await self._record_skeleton(
            SKELETON_ROLE,
            f"{programme}:{item.work_item_id}",
            "registered",
            binding,
            f"{item.work_item_id} is the walking skeleton of {programme}",
        )
        winner = await self._first_binding(programme)
        if winner is not None and winner.work_item_id != binding.work_item_id:
            reason = (
                f"{programme} already has walking skeleton {winner.work_item_id}; "
                f"{item.work_item_id} is refused"
            )
            await self._record_skeleton(
                SKELETON_REFUSED_ROLE,
                f"{programme}:{item.work_item_id}",
                "refused",
                binding,
                reason,
            )
            raise SkeletonError(reason)

    async def _record_skeleton(
        self, role: str, target: str, choice: str, binding: SkeletonBinding, reason: str
    ) -> None:
        await self._ledger.record_decision_once(
            DecisionRecord(
                actor=MANDATE_ACTOR,
                role=role,
                rung=RungType.L0,
                options_offered=(DecisionOption(option_id=choice, description=choice),),
                choice=choice,
                reasons=(reason,),
                evidence=tuple(
                    EvidenceReference(kind=kind, reference=ref, digest=_sha256(ref))
                    for kind, ref in binding_evidence(binding)
                ),
                target_version=target,
                workflow_version=_STEP_WORKFLOW,
                model_version="typed-rule",
                decided_at=datetime.now(UTC),
            ),
            self._wiring.stamp,
            "the skeleton record changed",
        )

    @staticmethod
    def _links(
        item: SkeletonWorkItem, prd_gate_id: UUID | None, skeleton: bool
    ) -> tuple[tuple[ArtifactLink, ...], tuple[DecisionLink, ...]]:
        """The PRD is upstream of the wave; its decision is held by the deciding role. A real
        initiative's PRD has no wave of its own here, so it links nothing."""
        if not skeleton or item.wave_pull is None:
            return (), ()
        artifact = (ArtifactLink(upstream=item.prd_pull, downstream=item.wave_pull),)
        if prd_gate_id is None:
            return artifact, ()
        decision = DecisionLink(
            artifact=item.prd_pull,
            downstream=item.wave_pull,
            decision_role=decision_role(GateClassType.INTENT, prd_gate_id),
            holder=item.deciding_role,
        )
        return artifact, (decision,)

    async def _digests(self, repo: str, commit: str, paths: Sequence[str]) -> dict[str, str]:
        """The digests of the paths at the commit's tree, by the contract's rule."""
        found = await recompute_digests(self._github, repo, commit, paths)
        if isinstance(found, str):
            raise SkeletonError(found)
        return found

    async def _attestation(
        self,
        item: SkeletonWorkItem,
        stage: SkeletonStageType,
        rule: GateRule,
        head: str,
        upstream_heads: dict[str, str],
        call: DecidingRoleCall,
    ) -> Attestation:
        """The attestation the deciding role's call decides on; its stamp is the call's own."""
        ref = self._pull(item, stage)
        paths = (item.prd_path,) if stage is SkeletonStageType.PRD else tuple(item.wave_paths)
        digests = await self._digests(ref.repo, head, paths)
        upstream: tuple[AttestedUpstream, ...] = ()
        if stage is SkeletonStageType.WAVE:
            upstream = (
                AttestedUpstream(
                    repo=f"{self._wiring.owner}/{item.prd_pull.repo}",
                    pull_request=item.prd_pull.number,
                    head=upstream_heads[f"{item.prd_pull.repo}#{item.prd_pull.number}"],
                ),
            )
        qualified = f"{self._wiring.owner}/{ref.repo}"
        signed_with = attestation_stamp(call.stamp, qualified)
        if isinstance(signed_with, str):
            raise SkeletonError(signed_with)
        return Attestation(
            initiative=item.initiative,
            gate=rule.gate.value,
            repo=f"{self._wiring.owner}/{ref.repo}",
            pull_request=ref.number,
            head=head,
            digests=digests,
            artifact_paths=paths,
            upstream_heads=upstream,
            stamp=signed_with,
        )

    async def _wave_spec(self, item: SkeletonWorkItem) -> WaveEvidenceSpec | None:
        """What the wave's evidence must match, from the PRD's recorded signoff; None when the
        deciding role has not signed the PRD."""
        prd_rule = await self._rule(item, SkeletonStageType.PRD)
        prd_head = await self._github.read_head_sha(item.prd_pull)
        record = await self._ledger.latest_decision_record(
            item.deciding_role, merge_decision_role(prd_rule, item.prd_pull), prd_head
        )
        if record is None:
            return None
        attestation = decided_attestation(record)
        if isinstance(attestation, str):
            raise SkeletonError(attestation)
        if attestation.artifact_paths != (item.prd_path,):
            raise SkeletonError("the PRD's attestation does not name the PRD file")
        owner_repo = f"{self._wiring.owner}/{item.prd_pull.repo}"
        digests = await self._digests(item.prd_pull.repo, attestation.head, (item.prd_path,))
        if digests != attestation.digests:
            raise SkeletonError("the PRD at the attested head is not what was attested")
        tree = await self._attestations.tree_blobs(owner_repo, attestation.head)
        contents = {
            item.prd_path: await self._attestations.blob(owner_repo, tree[item.prd_path][1])
        }
        found = EVIDENCE_BLOCK.search(contents[item.prd_path].decode("utf-8"))
        if found is None:
            raise SkeletonError("the signed PRD names no wave evidence")
        try:
            return WaveEvidenceSpec.model_validate(yaml.safe_load(found.group("body")))
        except (ValidationError, yaml.YAMLError) as error:
            raise SkeletonError("the wave evidence in the signed PRD is not readable") from error

    async def _wave(
        self, item: SkeletonWorkItem, checker: _RecordingChecker | None = None
    ) -> WaveEvidence | None:
        spec = await self._wave_spec(item)
        if spec is None:
            return None
        recording = checker or _RecordingChecker(self._evidence)
        return WaveEvidence(recording, {GateIdType.WAVE.value: spec}, self._wiring.owner)

    # Ledger reads.

    async def _sealed(self, gate_id: UUID) -> SealedCallRecord:
        async with self._postgres.get_session() as session:
            entry = await self._ledger_repository.find_by_type_and_gate(
                session, LedgerEntryType.SEALED_CALL, gate_id
            )
        if entry is None:
            raise SkeletonError("no call was sealed for this gate")
        return SealedCallRecord.model_validate(entry.payload)

    async def _sealed_call(self, gate_id: UUID) -> DecidingRoleCall | None:
        return (await self._sealed(gate_id)).call

    async def _upstream_heads_at_open(self, gate_id: UUID) -> dict[str, str]:
        """The upstream heads the deciding role's gate was opened against (repo#n to head)."""
        record = await self._ledger.latest_decision_record(
            MANDATE_ACTOR, GATE_OPENED_ROLE, str(gate_id)
        )
        if record is None:
            raise SkeletonError("no record of what the gate was opened against")
        found: dict[str, str] = {}
        for evidence in record.evidence:
            if evidence.kind == UPSTREAM_HEAD_EVIDENCE:
                name, _, head = evidence.reference.partition("@")
                found[name] = head
        return found

    # Steps.

    async def seed_sweep_checkpoints(self, issue_id: str) -> SeedReport:
        """Seed each governed branch's checkpoint where none exists (once per fresh ledger)."""
        item = await self._item(issue_id)
        seeded: list[str] = []
        present: list[str] = []
        for repo in item.sweep_repos:
            for branch in sorted(GOVERNED_BRANCHES):
                try:
                    await self._sweeps.seed_checkpoint(
                        self._github, repo, branch, self._wiring.stamp
                    )
                    seeded.append(f"{repo}/{branch}")
                except CheckpointExistsError:
                    present.append(f"{repo}/{branch}")
        return SeedReport(seeded=tuple(seeded), already_present=tuple(present))

    async def open_gate(self, issue_id: str, stage: SkeletonStageType) -> GateOpened:
        """Seal the deciding role's call, then post the brief on the stage's pull request."""
        item = await self._item(issue_id)
        ref = self._pull(item, stage)
        head = await self._github.read_head_sha(ref)
        gate_class = (
            GateClassType.INTENT if stage is SkeletonStageType.PRD else GateClassType.VERIFICATION
        )
        brief = GateBrief(
            gate_class=gate_class,
            title=f"Sign the toy {stage.value}",
            what_is_decided=f"Whether {ref.repo}#{ref.number} is signed at this head",
            options=(
                BriefOption(
                    option_id=APPROVE_CHOICE, description="Sign this head", impact="It is merged"
                ),
                BriefOption(
                    option_id=REQUEST_CHANGES_CHOICE,
                    description="Do not sign this head",
                    impact="It is not merged",
                ),
            ),
            recommendation=APPROVE_CHOICE,
            recommendation_reason="The toy change follows the toy PRD",
            head_sha=head,
            evidence=(
                EvidenceReference(
                    kind="pull-request", reference=f"{ref.repo}#{ref.number}", digest=_sha256(head)
                ),
            ),
            after_signoff="The pull request is merged at this head",
        )
        opened = await self._opening.open_gate(
            item.work_item_id, brief, ref, self._wiring.roles, self._github, self._wiring.stamp
        )
        upstream = (
            ()
            if stage is SkeletonStageType.PRD
            else (
                EvidenceReference(
                    kind=UPSTREAM_HEAD_EVIDENCE,
                    reference=f"{item.prd_pull.repo}#{item.prd_pull.number}@"
                    f"{await self._github.read_head_sha(item.prd_pull)}",
                    digest=_sha256(f"{item.prd_pull.repo}#{item.prd_pull.number}"),
                ),
            )
        )
        await self._ledger.record_decision_once(
            DecisionRecord(
                actor=MANDATE_ACTOR,
                role=GATE_OPENED_ROLE,
                rung=RungType.L2,
                options_offered=(DecisionOption(option_id="opened", description="Opened"),),
                choice="opened",
                reasons=(f"{stage.value} gate opened on {head}",),
                evidence=upstream,
                target_version=str(opened.gate_id),
                workflow_version=_STEP_WORKFLOW,
                model_version="mandate-rules",
                decided_at=datetime.now(UTC),
            ),
            self._wiring.stamp,
            "the gate was opened again",
        )
        call = await self._sealed_call(opened.gate_id)
        shown = False
        if call is not None:
            shown = any(part in opened.brief_body for part in (*call.reasons, *call.evidence_cited))
        return GateOpened(
            gate_id=opened.gate_id,
            sealed_entry_hash=opened.sealed.sealed_entry_hash,
            call_on_pull_request=shown,
        )

    async def check_unsigned_gate(
        self, issue_id: str, stage: SkeletonStageType, prd_gate_id: UUID | None
    ) -> CheckedGate:
        """Run the check before any signoff exists; Mandate posts failure with its reason."""
        item = await self._item(issue_id)
        rule = await self._rule(item, stage)
        links, decision_links = self._links(
            item, prd_gate_id, await self._is_skeleton(item, issue_id)
        )
        outcome = await self._checks.evaluate_and_post(
            self._github,
            self._pull(item, stage),
            rule,
            self._wiring.stamp,
            await self._rules(item),
            links,
            decision_links,
            await self._wave(item) if stage is SkeletonStageType.WAVE else None,
            await self._readiness_for(item, issue_id),
            item.programme,
        )
        return CheckedGate(state=outcome.state, head_sha=outcome.head_sha, reason=outcome.reason)

    async def settle_gate(
        self,
        issue_id: str,
        stage: SkeletonStageType,
        gate_id: UUID,
        prd_gate_id: UUID | None,
    ) -> GateSettled:
        """Record the deciding role's decision from its sealed call, then let Mandate's App apply
        the signoff and merge at the head the check passed on; reveal the call once merged."""
        item = await self._item(issue_id)
        ref = self._pull(item, stage)
        rule = await self._rule(item, stage)
        stamp = self._wiring.stamp
        sealed = await self._sealed(gate_id)
        call = sealed.call
        if call is None:
            return _not_settled("the gate has no sealed call, so no decision is recorded")
        if call.option not in (APPROVE_CHOICE, REQUEST_CHANGES_CHOICE):
            raise SkeletonError(f"the sealed call picks {call.option}, which is not an option")
        head = await self._github.read_head_sha(ref)
        if head != sealed.head_sha:
            return GateSettled(
                state=HEAD_MOVED,
                reason=f"the deciding role called on {sealed.head_sha} and the pull request is "
                f"now at {head}; the role must call again on the new head",
                head_sha=head,
                merge_commit=None,
                evidence_commit=None,
            )
        upstream_heads = await self._upstream_heads_at_open(gate_id)
        checker = _RecordingChecker(self._evidence)
        wave: WaveEvidence | None = None
        if stage is SkeletonStageType.WAVE:
            wave = await self._wave(item, checker)
            if wave is None:
                return _not_settled("the PRD has no recorded signoff, so no evidence spec exists")
            refusal = await self._verify_evidence(wave, rule, head, checker)
            if refusal is not None:
                return _not_settled(refusal, head)
        attestation = await self._attestation(item, stage, rule, head, upstream_heads, call)
        record = merge_decision_record(rule, ref, attestation, call.option, datetime.now(UTC))
        accepted = checker.accepted
        if accepted is not None:
            extra = (
                _evidence(VERIFIER_COMMIT_EVIDENCE, accepted.signer_digest),
                _evidence(
                    EVIDENCE_RUN_EVIDENCE,
                    f"{accepted.repository}@{accepted.commit} "
                    f"run {accepted.run_id}.{accepted.run_attempt}",
                ),
            )
            record = record.model_copy(update={"evidence": record.evidence + extra})
        await self._ledger.record_decision_once(record, stamp, "the deciding role decided again")
        links, decision_links = self._links(
            item, prd_gate_id, await self._is_skeleton(item, issue_id)
        )
        rules = await self._rules(item)
        outcome = await self._merges.settle(
            self._github,
            ref,
            rule,
            stamp,
            rules,
            links,
            decision_links,
            wave,
            await self._readiness_for(item, issue_id),
            item.programme,
        )
        for _ in range(_EVIDENCE_ATTEMPTS - 1):
            moved = outcome.state is MergeStateType.CHECK_FAILED and _MOVED_SIGNER in outcome.reason
            if not moved:
                break
            outcome = await self._merges.settle(
                self._github,
                ref,
                rule,
                stamp,
                rules,
                links,
                decision_links,
                wave,
                await self._readiness_for(item, issue_id),
                item.programme,
            )
        if outcome.state is MergeStateType.MERGED:
            await self._sealed_calls.reveal(gate_id, True, stamp)
        return GateSettled(
            state=outcome.state.value,
            reason=outcome.reason,
            head_sha=None if outcome.check is None else outcome.check.head_sha,
            merge_commit=outcome.merge_commit,
            evidence_commit=None if accepted is None else accepted.signer_digest,
        )

    async def _verify_evidence(
        self, wave: WaveEvidence, rule: GateRule, head: str, checker: _RecordingChecker
    ) -> str | None:
        """Verify the head's evidence now, so the decision records the commit it was trusted
        under; a 'main is now' refusal means the evidence is run again, up to a few times."""
        spec = wave.specs[rule.gate.value]
        reason = ""
        for _ in range(_EVIDENCE_ATTEMPTS):
            try:
                await checker.verify(spec.target_for(head))
                return None
            except EvidenceRefusal as refusal:
                reason = refusal.reason
                if _MOVED_SIGNER not in reason:
                    break
        return f"no run-signed evidence for this head: {reason}"

    async def refuse_app_at_l0(self, issue_id: str) -> L0Refusal:
        """Mandate's App applies the signoff on a pull request whose gate is at L0: the check
        refuses it, because an L0 gate is decided by a person."""
        item = await self._item(issue_id)
        ref = item.refusal_pull
        if ref is None:
            raise SkeletonError("the work item has no pull request for the L0 refusal probe")
        l0 = GateRule(
            gate=GateIdType.PRD,
            branch="develop",
            rung=RungType.L0,
            holders=frozenset({await self._github.app_login()}),
            artifact_paths=(item.prd_path,),
        )
        snapshot = await self._github.read_pull_request(ref)
        digests = await self._digests(ref.repo, snapshot.head_sha, (item.prd_path,))
        qualified = f"{self._wiring.owner}/{ref.repo}"
        attestation = Attestation(
            initiative=item.initiative,
            gate=l0.gate.value,
            repo=qualified,
            pull_request=ref.number,
            head=snapshot.head_sha,
            digests=digests,
            artifact_paths=(item.prd_path,),
            upstream_heads=(),
            stamp=AttestationStamp(
                contract_version=CONTRACT_VERSION,
                skill="l0-refusal-probe",
                skill_version="none",
                profile="mandate",
                kind="initiative",
                repo=qualified,
                role="l0-refusal-probe",
                model="none",
            ),
        )
        await self._github.add_label(ref, l0.approved_label)
        await self._github.approve_pull(ref, snapshot.head_sha, attestation_body(attestation))
        if snapshot.is_draft:
            await self._github.mark_pull_ready(ref)
        outcome = await self._checks.evaluate_and_post(
            self._github,
            ref,
            l0,
            self._wiring.stamp,
            (l0,),
            readiness=await self._readiness_for(item, issue_id),
        )
        return L0Refusal(state=outcome.state, reason=outcome.reason)

    async def recheck_open_gates(self, issue_id: str, prd_gate_id: UUID | None) -> RecheckResult:
        """Re-evaluate every open pull request into a governed branch of the work item's repos."""
        item = await self._item(issue_id)
        links, decision_links = self._links(
            item, prd_gate_id, await self._is_skeleton(item, issue_id)
        )
        report = await self._checks.recheck_open_gates(
            self._github,
            item.sweep_repos,
            await self._rules(item),
            self._wiring.stamp,
            links,
            decision_links,
            await self._wave(item) if await self._is_skeleton(item, issue_id) else None,
            await self._readiness_for(item, issue_id),
            item.programme,
        )
        return RecheckResult(report=report)

    async def sweep_governed_branches(self, issue_id: str) -> SweepResult:
        """One sweep over the governed repositories against the baselines the work item carries."""
        item = await self._item(issue_id)
        config = SweepConfig(
            repos=item.sweep_repos,
            mandate_login=await self._github.app_login(),
            baselines=item.baselines,
        )
        return SweepResult(
            report=await self._sweeps.sweep(self._github, config, self._wiring.stamp)
        )


def _evidence(kind: str, reference: str) -> EvidenceReference:
    return EvidenceReference(kind=kind, reference=reference, digest=_sha256(reference))


def _not_settled(reason: str, head: str | None = None) -> GateSettled:
    return GateSettled(
        state=MergeStateType.NOT_SIGNED.value,
        reason=reason,
        head_sha=head,
        merge_commit=None,
        evidence_commit=None,
    )
