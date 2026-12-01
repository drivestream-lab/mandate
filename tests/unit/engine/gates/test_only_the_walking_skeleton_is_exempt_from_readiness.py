"""Only the work item that deployed configuration names, bound by the ledger's record to its
digest and PRD pull request, is exempt from readiness. Any other item needs a finished readiness
stage, and where none is wired the gate gets nothing and so fails."""

from uuid import UUID, uuid4

import pytest

from src.engine.gates.readiness_rules import (
    ReadinessChoiceType,
    SkeletonBinding,
    binding_evidence,
    binding_from,
    is_trusted_skeleton,
    is_walking_skeleton,
    readiness_choice,
    readiness_key,
)
from src.models.gate_models import PullRequestRef
from src.models.skeleton_models import TrustedSkeleton

PULL = PullRequestRef(repo="mandate-sandbox-meta", number=12)
ITEM = UUID(int=7)
CONFIG = (TrustedSkeleton(programme="sandbox", work_item_id=ITEM, prd_pull=PULL),)


@pytest.mark.req("REQ-27")
def test_the_skeleton_gets_its_exemption_and_any_other_item_the_requirement() -> None:
    assert readiness_choice(True, True) is ReadinessChoiceType.EXEMPTION
    assert readiness_choice(True, False) is ReadinessChoiceType.EXEMPTION
    assert readiness_choice(False, True) is ReadinessChoiceType.REQUIREMENT


@pytest.mark.req("REQ-27")
def test_with_no_readiness_wired_a_real_item_gets_nothing_so_the_gate_fails_closed() -> None:
    assert readiness_choice(False, False) is ReadinessChoiceType.NOT_WIRED


@pytest.mark.req("REQ-27")
def test_only_configuration_can_name_the_skeleton() -> None:
    assert is_trusted_skeleton(CONFIG, "sandbox", ITEM, PULL)
    assert not is_trusted_skeleton(CONFIG, "sandbox", uuid4(), PULL)
    assert not is_trusted_skeleton(CONFIG, "sandbox", ITEM, PullRequestRef(repo="x", number=1))
    assert not is_trusted_skeleton(CONFIG, "other", ITEM, PULL)
    assert not is_trusted_skeleton(CONFIG, None, ITEM, PULL)
    assert not is_trusted_skeleton((), "sandbox", ITEM, PULL)


@pytest.mark.req("REQ-27")
def test_the_exemption_covers_only_the_recorded_item_digest_and_pull_request() -> None:
    bound = SkeletonBinding(str(ITEM), "d" * 64, readiness_key(PULL))
    assert is_walking_skeleton(bound, str(ITEM), "d" * 64, "mandate-sandbox-meta#12")
    assert not is_walking_skeleton(bound, str(uuid4()), "d" * 64, "mandate-sandbox-meta#12")
    assert not is_walking_skeleton(bound, str(ITEM), "e" * 64, "mandate-sandbox-meta#12")
    assert not is_walking_skeleton(bound, str(ITEM), "d" * 64, "mandate-sandbox-meta#13")
    assert not is_walking_skeleton(None, str(ITEM), "d" * 64, "mandate-sandbox-meta#12")


@pytest.mark.req("REQ-27")
def test_a_record_binds_all_three_facts_exactly_once_or_binds_nothing() -> None:
    bound = SkeletonBinding("a", "b", "c")
    assert binding_from(binding_evidence(bound)) == bound
    assert binding_from(binding_evidence(bound)[:2]) is None
    assert binding_from((*binding_evidence(bound), ("work-item", "z"))) is None
    assert binding_from(()) is None
