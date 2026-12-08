"""Taking the lane's merged papers back out of develop, the way the contract does it: a forge
commit that deletes `docs/prd/<id>.md` (the closure gate drops the promoted PRD), a ready pull
request, and mandate-test signing and settling the closure gate at L2. Nothing is pushed to develop
directly."""

from datetime import UTC, datetime
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, TypeAdapter

from src.business_services.release.merge_service import MergeService, MergeStateType
from src.engine.gates.merge_rules import APPROVE_CHOICE, merge_decision_record
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.models.gate_models import PullRequestRef
from src.models.ledger_models import RungType
from src.models.lane_models import ForgeCommitRequest, ForgePullRequestRequest
from src.models.signoff_models import GateIdType, GateRule
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.journey_support import RunNamespace, SandboxGitHub
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.v3_signoff import ARTIFACT_PATH, journey_attestation


class _Numbered(BaseModel):
    model_config = ConfigDict(extra="ignore")

    number: int


_PULL_NUMBERS = TypeAdapter(list[_Numbered])


def delete_branches(branches: list[str], token: str) -> None:
    """Close any pull request still open from, and delete, the work branches of this run's own
    items only (the ones the walk recorded). A branch that is already gone is fine."""
    with httpx.Client(
        base_url=f"https://api.github.com/repos/drivestream-lab/{META_REPO}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    ) as client:
        for branch in dict.fromkeys(branches):
            open_pulls = client.get(
                "/pulls", params={"state": "open", "head": f"drivestream-lab:{branch}"}
            )
            if open_pulls.status_code == 200:
                for number in _PULL_NUMBERS.validate_json(open_pulls.content):
                    client.patch(f"/pulls/{number.number}", json={"state": "closed"})
            response = client.delete(f"/git/refs/heads/{branch}")
            assert response.status_code in (204, 404, 422), (branch, response.status_code)


CLEANUP_GATE = GateIdType.CLOSURE
"""The gate whose sign drops the promoted PRD (delivery-contract close.drop: closure: [prd, finding])."""


async def revert_prds(
    initiatives: list[str],
    forge: GitHubForgeService,
    github: GitHubAppService,
    services: Services,
    sandbox: SandboxGitHub,
    namespace: RunNamespace,
    mandate_token: str,
) -> int | None:
    """Delete the promoted PRDs of these initiatives from develop through the closure gate. Returns
    the cleanup pull request, or None when none of them is on develop any more."""
    on_develop = set(await forge.read_tree_files(META_REPO, "develop"))
    gone = sorted(f"docs/prd/{i}.md" for i in initiatives if f"docs/prd/{i}.md" in on_develop)
    if not gone:
        return None
    branch = namespace.branch(f"cleanup-{uuid4().hex[:6]}")
    await forge.commit_files(
        META_REPO,
        branch,
        "develop",
        ForgeCommitRequest(
            work_item=f"cleanup-{namespace.run_id}",
            node="cleanup",
            visit=1,
            message=f"journey cleanup: drop {len(gone)} promoted PRD(s)",
            deletes=tuple(gone),
        ),
    )
    pull = await forge.open_pull(
        META_REPO,
        ForgePullRequestRequest(
            work_item=f"cleanup-{namespace.run_id}",
            title=f"[{namespace.prefix}] journey cleanup",
            body="Drops the promoted PRDs the lane journeys merged.",
            revise_labels=(),  # the forge labels only an existing pull request: done below
            head=branch,
        ),
    )
    sandbox.track_pull_request(META_REPO, pull.number)
    ref = PullRequestRef(repo=META_REPO, number=pull.number)
    await forge.add_label(ref, f"{CLEANUP_GATE.value}/revised")
    rule = GateRule(
        gate=CLEANUP_GATE,
        branch="develop",
        rung=RungType.L2,
        holders=frozenset({await github.app_login()}),
        artifact_paths=(ARTIFACT_PATH,),
        deciding_role="journey-cleanup",
    )
    attestation = journey_attestation(
        META_REPO, pull.number, pull.head_sha, CLEANUP_GATE.value, mandate_token
    )
    await services.ledger.record_decision_once(
        merge_decision_record(rule, ref, attestation, APPROVE_CHOICE, datetime.now(UTC)),
        STAMP,
        "the deciding role changed its decision",
    )
    outcome = await MergeService(services.check, services.ledger).settle(github, ref, rule, STAMP)
    assert outcome.state is MergeStateType.MERGED, outcome.reason
    return pull.number
