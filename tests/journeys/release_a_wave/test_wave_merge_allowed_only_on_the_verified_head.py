"""Journey: a wave passes the check only with run-signed evidence for its exact head, and Mandate
merges only where it signs.

Real wave branch on mandate-sandbox-svc with a caller workflow that runs on push, real evidence,
the signoff by mandate-challenger, the check posted by Mandate's own App. A head that moves fails
until its own evidence exists. At L0 Mandate does not merge. At L2 Mandate's App applies the
signoff on a sandbox pull request and merges with the sha pinned to the verified head.
"""

import time
from datetime import UTC, datetime

import pytest

from src.business_services.gates.gate_decision_check_service import WaveEvidence
from src.business_services.release.evidence_verification_service import (
    EvidenceVerificationService,
)
from src.business_services.release.merge_service import MergeService, MergeStateType
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.postgres_service import PostgresService
from src.models.evidence_models import WaveEvidenceSpec
from src.models.ledger_models import RungType
from src.engine.gates.merge_rules import (
    APPROVE_CHOICE,
    REQUEST_CHANGES_CHOICE,
    merge_decision_record,
)
from src.models.signoff_models import (
    ArtifactLink,
    Attestation,
    GateDecisionStateType,
    GateIdType,
    GateRule,
)
from tests.journeys.v3_signoff import ARTIFACT_PATH, journey_attestation
from tests.journeys.journey_support import SandboxGitHub
from tests.journeys.release_a_wave.conftest import FULL_REPO, TEST_SET, WaveBuilder
from tests.journeys.release_a_wave.support import (
    OWNER,
    SandboxPull,
    commit_parents,
    open_pull,
    pull_state,
)
from tests.journeys.sign_a_gate.conftest import SIGNER_LOGIN
from tests.journeys.sign_a_gate.support import STAMP, Services

SVC = "mandate-sandbox-svc"
META = "mandate-sandbox-meta"
GATE = GateIdType.WAVE
MERGE_GATE = GateIdType.CLOSURE
_L2 = GateRule(
    gate=GATE,
    branch="develop",
    rung=RungType.L2,
    holders=frozenset({SIGNER_LOGIN}),
    artifact_paths=(ARTIFACT_PATH,),
)
_L0 = GateRule(
    gate=GATE,
    branch="develop",
    rung=RungType.L0,
    holders=frozenset({SIGNER_LOGIN}),
    artifact_paths=(ARTIFACT_PATH,),
)

pytestmark = pytest.mark.gate_app_only


def _spec(workflow: str, digest: str) -> WaveEvidenceSpec:
    return WaveEvidenceSpec(
        repository=FULL_REPO,
        caller_workflow=workflow,
        test_set=TEST_SET,
        expected_test_set_digest=digest,
    )


@pytest.mark.req("REQ-63")
@pytest.mark.req("REQ-108")
async def test_a_wave_passes_only_with_evidence_for_the_exact_head_and_mandate_never_merges_at_l0(
    postgres: PostgresService,
    github_app: GitHubAppService,
    wave_builder: WaveBuilder,
    evidence_service: EvidenceVerificationService,
    signed_off_digest: str,
    author_token: str,
    signer_token: str,
    mandate_token: str,
    run_namespace: object,
    sandbox_github: SandboxGitHub,
) -> None:
    services = Services(postgres)
    wave = wave_builder.wave_branch("wave-merge")
    assert wave_builder.wait_for_run(wave.head) == "success"
    pull = open_pull(
        SVC, wave.branch, author_token, signer_token, mandate_token, "[journey] wave", False
    )
    extra: list[SandboxPull] = []
    try:
        assert pull.head_sha() == wave.head
        # The wave's upstream gate has a pull request of its own, whose head the holder attests.
        upstream = open_pull(
            SVC,
            sandbox_github.create_branch(SVC, "wave-merge-upstream"),
            author_token,
            signer_token,
            mandate_token,
            "[journey] wave upstream",
            False,
            "wave-merge-upstream",
        )
        extra.append(upstream)
        links = (ArtifactLink(upstream=upstream.ref, downstream=pull.ref),)
        attested = [(upstream.ref, upstream.head_sha())]
        pull.signer_signs(GATE.value, attested)
        right = WaveEvidence(
            evidence_service, {GATE.value: _spec(wave.workflow, signed_off_digest)}, OWNER
        )
        wrong = WaveEvidence(evidence_service, {GATE.value: _spec(wave.workflow, "0" * 64)}, OWNER)

        # A wave gate checked with no evidence settings cannot pass: evidence cannot be omitted.
        omitted = await services.check.evaluate_and_post(
            github_app, pull.ref, _L2, STAMP, links=links
        )
        assert omitted.state is GateDecisionStateType.FAILURE
        assert "needs run-signed evidence" in omitted.reason, omitted.reason

        # Evidence for this head, as the caller fixed it at spec sign-off: the check passes.
        passed = await services.check.evaluate_and_post(
            github_app, pull.ref, _L2, STAMP, links=links, wave=right
        )
        assert passed.state is GateDecisionStateType.SUCCESS, passed.reason
        assert "evidence run" in passed.reason
        posted = pull.gate_decision()
        assert posted is not None and posted.state == "success"

        # The same signoff over another test set than the one fixed at sign-off: failure.
        refused = await services.check.evaluate_and_post(
            github_app, pull.ref, _L2, STAMP, links=links, wave=wrong
        )
        assert refused.state is GateDecisionStateType.FAILURE
        assert "no run-signed evidence" in refused.reason and "sign-off" in refused.reason

        # At L0 the merger the workflow names merges; Mandate checks and does not merge.
        merges = MergeService(services.check, services.ledger)
        at_l0 = await merges.settle(github_app, pull.ref, _L0, STAMP, links=links, wave=right)
        assert at_l0.state is MergeStateType.LEFT_TO_MERGER
        assert at_l0.check is not None and at_l0.check.state is GateDecisionStateType.FAILURE
        assert pull_state(SVC, mandate_token, pull.ref.number) == "open"

        # The head moves: the signoff and the evidence are for the old head. Signed again, the
        # new head still fails until the run for it has produced its own evidence.
        moved = wave_builder.push_file(wave.branch, "wave-merge-more.txt", "more")
        deadline = time.monotonic() + 240
        while pull.head_sha() != moved and time.monotonic() < deadline:
            time.sleep(1)
        assert pull.head_sha() == moved
        pull.signer_signs(GATE.value, [(upstream.ref, upstream.head_sha())])
        early = await services.check.evaluate_and_post(
            github_app, pull.ref, _L2, STAMP, links=links, wave=right
        )
        assert early.state is GateDecisionStateType.FAILURE and early.head_sha == moved
        assert "no run-signed evidence" in early.reason, early.reason
        wave_builder.wait_for_run(moved)
        later = await services.check.evaluate_and_post(
            github_app, pull.ref, _L2, STAMP, links=links, wave=right
        )
        assert later.state is GateDecisionStateType.SUCCESS, later.reason
        assert later.head_sha == moved
        assert (await services.ledger.verify()).is_intact
    finally:
        for other in extra:
            other.close()
        pull.close()


@pytest.mark.req("REQ-63")
async def test_at_l2_mandates_app_applies_the_signoff_and_merges_at_the_verified_head(
    postgres: PostgresService,
    github_app: GitHubAppService,
    sandbox_github: SandboxGitHub,
    author_token: str,
    signer_token: str,
    mandate_token: str,
) -> None:
    services = Services(postgres)
    app_login = await github_app.app_login()
    rule = GateRule(
        gate=MERGE_GATE,
        branch="develop",
        rung=RungType.L2,
        holders=frozenset({app_login}),
        artifact_paths=(ARTIFACT_PATH,),
        deciding_role="journey-deciding-role",
    )
    branch = sandbox_github.create_branch(META, "mandate-merges")
    pull = open_pull(
        META,
        branch,
        author_token,
        signer_token,
        mandate_token,
        "[journey] mandate merges",
        False,
        "mandate-merges",
    )
    try:
        first = pull.head_sha()
        merges = MergeService(services.check, services.ledger)

        def attestation(head: str) -> Attestation:
            return journey_attestation(META, pull.ref.number, head, MERGE_GATE.value, mandate_token)

        async def record(head: str, choice: str) -> None:
            await services.ledger.record_decision_once(
                merge_decision_record(rule, pull.ref, attestation(head), choice, datetime.now(UTC)),
                STAMP,
                "the deciding role changed its decision",
            )

        # Nothing recorded by the deciding role: Mandate's App signs nothing and merges nothing.
        bare = await merges.settle(github_app, pull.ref, rule, STAMP)
        assert bare.state is MergeStateType.NOT_SIGNED and "no decision" in bare.reason
        # A recorded request for changes is not an approve.
        await record(first, REQUEST_CHANGES_CHOICE)
        declined = await merges.settle(github_app, pull.ref, rule, STAMP)
        assert declined.state is MergeStateType.NOT_SIGNED and "request_changes" in declined.reason
        # The head moves: the decision was for the old head, so there is none for this one.
        moved = pull.author_pushes("mandate-merges-moved")
        stale = await merges.settle(github_app, pull.ref, rule, STAMP)
        assert stale.state is MergeStateType.NOT_SIGNED
        assert pull_state(META, mandate_token, pull.ref.number) == "open"

        # The deciding role approves this head: Mandate's App signs with that attestation and merges.
        await record(moved, APPROVE_CHOICE)
        outcome = await merges.settle(github_app, pull.ref, rule, STAMP)
        assert outcome.state is MergeStateType.MERGED, outcome.reason
        assert outcome.check is not None and outcome.check.head_sha == moved
        assert pull_state(META, mandate_token, pull.ref.number) == "merged"
        assert moved in commit_parents(META, mandate_token, outcome.merge_commit or "")
        assert (await services.ledger.verify()).is_intact
    finally:
        pull.close()


@pytest.mark.req("REQ-63")
@pytest.mark.req("REQ-42")
async def test_a_void_after_the_deciding_roles_decision_is_not_revived_by_a_head_that_returns(
    postgres: PostgresService,
    github_app: GitHubAppService,
    sandbox_github: SandboxGitHub,
    author_token: str,
    signer_token: str,
    mandate_token: str,
) -> None:
    services = Services(postgres)
    app_login = await github_app.app_login()
    plain = GateRule(
        gate=MERGE_GATE,
        branch="develop",
        rung=RungType.L2,
        holders=frozenset({app_login, SIGNER_LOGIN}),
        artifact_paths=(ARTIFACT_PATH,),
        deciding_role="journey-deciding-role",
    )
    branch = sandbox_github.create_branch(META, "no-revival")
    pull = open_pull(
        META,
        branch,
        author_token,
        signer_token,
        mandate_token,
        "[journey] no revival",
        False,
        "no-revival",
    )
    try:
        a_head = pull.head_sha()
        attestation = journey_attestation(
            META, pull.ref.number, a_head, plain.gate.value, mandate_token
        )
        decision = merge_decision_record(
            plain, pull.ref, attestation, APPROVE_CHOICE, datetime.now(UTC)
        )
        await services.ledger.append_decision(decision, STAMP)

        # The holder signs A and the check records the signoff; then B is pushed and the check
        # voids it. The void is recorded after the deciding role's decision.
        pull.signer_signs(plain.gate.value)
        signed = await services.check.evaluate_and_post(github_app, pull.ref, plain, STAMP)
        assert signed.state is GateDecisionStateType.SUCCESS, signed.reason
        pull.author_pushes("no-revival-b")
        voided = await services.check.evaluate_and_post(github_app, pull.ref, plain, STAMP)
        assert voided.state is GateDecisionStateType.FAILURE

        # The branch goes back to A. The decision on A is older than the void, so Mandate's App
        # applies and merges nothing until the deciding role decides again.
        pull.author_force_pushes_to(a_head)
        merges = MergeService(services.check, services.ledger)
        refused = await merges.settle(github_app, pull.ref, plain, STAMP)
        assert refused.state is MergeStateType.NOT_SIGNED, refused.reason
        assert "voided after the deciding role decided" in refused.reason
        assert pull_state(META, mandate_token, pull.ref.number) == "open"
    finally:
        pull.close()
