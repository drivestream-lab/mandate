"""Journey: a programme has one walking skeleton, named by one ledger record that Mandate writes
when the skeleton's work item is filed. The exemption from readiness is for that item alone.

Real Postgres (the ledger) and the pinned Paperclip (the work items are filed there). No GitHub
write is made.
"""

import uuid

import pytest

from src.business_services.gates.gate_opening_service import GateOpeningService
from src.business_services.gates.sealed_call_service import SealedCallService
from src.business_services.release.evidence_verification_service import (
    EvidenceVerificationService,
)
from src.business_services.release.merge_service import MergeService
from src.business_services.release.unguarded_merge_sweep_service import (
    UnguardedMergeSweepService,
)
from src.business_services.runner.walking_skeleton_runner_service import (
    SkeletonError,
    SkeletonWiring,
    WalkingSkeletonRunnerService,
)
from src.database.postgres.repository.gates.gate_repository import GateRepository
from src.engine.gates.readiness_rules import (
    SKELETON_INITIATIVE,
    SKELETON_REFUSED_ROLE,
    SKELETON_ROLE,
)
from src.infra_services.attestation_service import AttestationService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import PullRequestRef, RoleBrief
from src.models.ledger_models import DecisionRecord, LedgerEntryType
from src.models.reviewers_models import ReviewersProgramme
from src.models.workflow_activity_models import SkeletonWorkItem
from tests.journeys.sign_a_gate.support import STAMP, Services

PROGRAMME = "skeleton-record"
_PULL = PullRequestRef(repo="mandate-sandbox-meta", number=1)


class _NoRole:
    async def request_call(self, brief: RoleBrief) -> str | None:
        raise RuntimeError("no gate is opened in this journey")


def _item(initiative: str, programme: str | None = PROGRAMME) -> SkeletonWorkItem:
    return SkeletonWorkItem(
        work_item_id=uuid.uuid4(),
        initiative=initiative,
        deciding_role="mandate-challenger",
        prd_pull=_PULL,
        prd_path="docs/prd/x.md",
        wave_paths=("docs/prd/x.md",),
        wave_pull=_PULL,
        refusal_pull=_PULL,
        sweep_repos=("mandate-sandbox-meta",),
        baselines=(),
        programme=(
            None
            if programme is None
            else ReviewersProgramme(
                meta_repo="mandate-sandbox-meta",
                meta_commit="a" * 40,
                programme=programme,
                work_item_id=uuid.uuid4(),
                holders=frozenset({"someone"}),
            )
        ),
    )


async def _records(services: Services, role: str) -> list[DecisionRecord]:
    async with services.postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    found = [
        DecisionRecord.model_validate(e.payload)
        for e in entries
        if e.entry_type == LedgerEntryType.DECISION
    ]
    return [r for r in found if r.role == role]


@pytest.mark.req("REQ-27")
async def test_the_skeleton_is_named_once_and_only_the_named_item_is_exempt(
    postgres: PostgresService,
    paperclip: PaperclipService,
    github_app: GitHubAppService,
    attestations: AttestationService,
    evidence_service: EvidenceVerificationService,
) -> None:
    services = Services(postgres)
    sealed = SealedCallService(postgres, services.ledger, services.repository)
    runner = WalkingSkeletonRunnerService(
        paperclip,
        github_app,
        postgres,
        services.ledger,
        services.repository,
        sealed,
        GateOpeningService(postgres, GateRepository(), sealed),
        services.check,
        MergeService(services.check, services.ledger),
        UnguardedMergeSweepService(services.ledger),
        evidence_service,
        attestations,
        SkeletonWiring(roles=_NoRole(), stamp=STAMP, owner="drivestream-lab"),
    )
    skeleton = _item(SKELETON_INITIATIVE)

    # Filing the skeleton writes its record, once; filing the same item again changes nothing.
    issue = await runner.file_work_item(skeleton)
    assert len(await _records(services, SKELETON_ROLE)) == 1
    assert await runner.file_work_item(skeleton) == issue
    assert len(await _records(services, SKELETON_ROLE)) == 1
    assert await runner.is_walking_skeleton(issue)

    # A different item for the same programme is refused, and the refusal is recorded.
    other = _item(SKELETON_INITIATIVE)
    with pytest.raises(SkeletonError, match="already has walking skeleton"):
        await runner.file_work_item(other)
    refusals = await _records(services, SKELETON_REFUSED_ROLE)
    assert [r.choice for r in refusals] == ["refused"]
    assert len(await _records(services, SKELETON_ROLE)) == 1

    # An item of another initiative, even in the same programme, is never registered or exempt.
    probe = await runner.file_work_item(_item("INIT-PROBE"))
    assert not await runner.is_walking_skeleton(probe)
    # The same holds for an item filed with no programme: it has its own key.
    unscoped = await runner.file_work_item(_item("init-0123456789", None))
    assert not await runner.is_walking_skeleton(unscoped)
    assert len(await _records(services, SKELETON_ROLE)) == 1
    assert (await services.ledger.verify()).is_intact
