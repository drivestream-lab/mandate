"""The rc.7 pin, a signed prd gate and its facts, shared by the merge gate unit tests."""

from src.engine.gates.reviewers_rules import parse_reviewers
from src.engine.workflows.contract_rules import parse_workflow
from src.models.contract_models import PinnedContract
from datetime import UTC, datetime

from src.models.merge_gate_models import (
    DropEntry,
    GateDecisionFacts,
    GateReview,
    PushScan,
    ReviewersAtBase,
    SignEntry,
)
from src.models.pin_script_models import (
    AttestRecord,
    AttestStamp,
    CheckResult,
    CheckVerdictType,
)
from src.models.reviewers_models import ChangedFiles
from src.models.signoff_models import ReviewStateType
from tests.unit.engine.gates.reviewers_support import ORG, SANDBOX
from tests.unit.engine.workflows.step_support import WORKFLOW_TEXT, contract

ITEM = "INIT-7"
H = "1" * 40
H_PRIME = "2" * 40
GATE_APP = "mandate-test[bot]"
REPO = "drivestream-lab/mandate-sandbox-meta"
PIN = PinnedContract(
    repo="drivestream-lab/prayog-skills",
    ref="v3.0.0-rc.7",
    commit="7a1dd09" + "0" * 33,
    contract=contract(),
    workflow=parse_workflow(WORKFLOW_TEXT),
)
REVIEWERS = ReviewersAtBase(
    entries=parse_reviewers(SANDBOX, ORG), read_from="develop", repo_role="meta"
)


def record(
    gate: str = "prd",
    role: str = "intent-decider",
    model: str = "m",
    digest: str = "d" * 64,
    paths: tuple[str, ...] = (f"docs/prd/{ITEM}.md",),
) -> AttestRecord:
    return AttestRecord.model_validate(
        {
            "initiative": ITEM,
            "gate": gate,
            "repo": REPO,
            "pull-request": 5,
            "head": H_PRIME,
            "facts-head": H,
            "artifact-paths": list(paths),
            "digests": {path: digest for path in paths},
            "upstream-heads": [],
            "stamp": AttestStamp.model_validate(
                {
                    "contract-version": "3",
                    "skill": "sign-gate",
                    "skill-version": "3.0.0-rc.7",
                    "profile": "mandate",
                    "kind": "initiative",
                    "repo": REPO,
                    "role": role,
                    "lane": "ops",
                    "model": model,
                }
            ),
        }
    )


def approve(
    attestation: AttestRecord | None = None,
    state: ReviewStateType = ReviewStateType.APPROVED,
    reviewer: str = GATE_APP,
    commit: str = H_PRIME,
    review_id: int = 10,
) -> GateReview:
    return GateReview(
        review_id=review_id,
        reviewer=reviewer,
        state=state,
        commit_id=commit,
        submitted_at=APPROVED_AT,
        attestation=attestation or record(),
    )


APPROVED_AT = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
READINESS = f"docs/readiness/{ITEM}/"


def check(
    verdict: CheckVerdictType = CheckVerdictType.PASS,
    node: str = "prd",
    drop: tuple[str, ...] = (READINESS,),
) -> CheckResult:
    return CheckResult(
        schema_version=1,
        node=node,
        kind="initiative",
        id=ITEM,
        validator="prd_gate.py",
        verdict=verdict,
        findings=[],
        outcome=None,
        handoff=None,
        next=[],
        drop=list(drop),
        accepted_risks=[],
    )


def facts(**changes: object) -> GateDecisionFacts:
    """A prd gate that passes every condition; each test changes one thing."""
    base = GateDecisionFacts(
        gate="prd",
        item_id=ITEM,
        superseded_id=None,
        repo=REPO,
        pull_request=5,
        base_ref="develop",
        head=H_PRIME,
        gate_app=GATE_APP,
        reviews=(approve(),),
        re_attest=record(model="<recorded at sign time>"),
        head_parent=H,
        facts_check=check(),
        reviewers=REVIEWERS,
        changed=ChangedFiles(paths=(f"docs/prd/{ITEM}.md",), complete=True),
        drop=(DropEntry(path=READINESS, is_symlink=False),),
        adr_dir=None,
        labels=(),
        upstream=None,
        sign_entry=SignEntry(review_id=10, head=H_PRIME, current=True),
        pushes_after_approve=PushScan(events=(), complete=True),
    )
    return base.model_copy(update=changes)
