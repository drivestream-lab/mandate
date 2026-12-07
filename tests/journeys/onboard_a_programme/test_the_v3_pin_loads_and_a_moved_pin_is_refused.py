"""Journey: the pinned v3 contract and workflow load from prayog-skills; a moved pin is refused."""

import pytest

from src.business_services.programmes.programme_from_meta_service import ProgrammeFromMetaService
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeNotReadyError,
    ProgrammeReadinessService,
)
from src.models.programme_models import Programme, ReadinessCheckType
from tests.journeys.onboard_a_programme.conftest import META_REPO

pytestmark = [pytest.mark.req("REQ-22"), pytest.mark.req("REQ-23"), pytest.mark.req("REQ-24")]


@pytest.fixture
async def programme(
    programme_from_meta: ProgrammeFromMetaService, meta_commit: str, role_agents: tuple[str, ...]
) -> Programme:
    return await programme_from_meta.create_programme(META_REPO, meta_commit)


async def test_the_v3_pin_loads_ids_gates_labels_and_the_attestation_format_from_the_release(
    pinned_release: tuple[str, str, str], readiness: ProgrammeReadinessService, programme: Programme
) -> None:
    pinned = await readiness.pinned_contract(programme)

    contract = pinned.contract
    repo, ref, commit = pinned_release
    assert (pinned.repo, pinned.ref) == (repo, ref)
    assert pinned.commit == commit  # the commit the meta repo's submodule is at
    assert contract.reference == "sdd-delivery/v3"
    assert pinned.workflow.contract == "sdd-delivery/v3"
    assert contract.kinds[0] == "initiative"
    assert set(contract.merge_gates) == {"prd", "spec", "wave", "release", "rollout", "closure"}
    wave = contract.merge_gates["wave"]
    assert (wave.gate_class, wave.decider, wave.upstream) == (
        "verification",
        "release-decider",
        "spec",
    )
    assert contract.merge_gates["prd"].upstream is None
    assert contract.derived_labels.gates == ("approved", "revised", "stale")
    assert (contract.derived_labels.kind_prefix, contract.derived_labels.hold) == ("kind/", "hold")
    assert contract.artifacts["outline"].path == "docs/outline/{id}.md"
    assert contract.artifacts["prd"].role == "meta"
    attestation = contract.records.attestation
    assert (attestation.location, attestation.format) == ("approve-review-body", "yaml")
    assert attestation.top_level_key == "attestation"
    assert attestation.digest.algorithm == "sha256"
    assert contract.stamp.fields[0] == "contract-version"
    assert set(pinned.workflow.kinds) >= {"initiative"}


async def test_a_meta_repo_pin_that_moved_from_the_programmes_is_refused_with_the_cause(
    pinned_release: tuple[str, str, str],
    readiness: ProgrammeReadinessService,
    programme: Programme,
    meta_commit_pinning_a_missing_tag: str,
) -> None:
    moved = programme.model_copy(update={"meta_commit": meta_commit_pinning_a_missing_tag})

    with pytest.raises(ProgrammeNotReadyError) as refused:
        await readiness.pinned_contract(moved)

    [failure] = refused.value.report.failures
    assert failure.check is ReadinessCheckType.WORKFLOW
    assert (
        "the meta repo pins sdd-delivery/v3 from drivestream-lab/prayog-skills at v9.9.9, "
        f"the programme pins sdd-delivery/v3 from {pinned_release[0]} at {pinned_release[1]}"
    ) in failure.cause
