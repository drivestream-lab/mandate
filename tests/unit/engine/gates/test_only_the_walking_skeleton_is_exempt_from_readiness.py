"""Only the work item the ledger's walking-skeleton record names is exempt from readiness; any
other work item, and every item of a programme with no record, needs a finished readiness stage."""

import pytest

from src.engine.gates.readiness_rules import (
    UNSCOPED_PROGRAMME,
    is_walking_skeleton,
    readiness_key,
    skeleton_programme,
)
from src.models.gate_models import PullRequestRef


@pytest.mark.req("REQ-27")
def test_only_the_named_item_is_the_skeleton() -> None:
    assert is_walking_skeleton("item-a", "item-a")
    assert not is_walking_skeleton("item-a", "item-b")
    assert not is_walking_skeleton("item-a", "ITEM-A")


@pytest.mark.req("REQ-27")
def test_with_no_record_no_work_item_is_the_skeleton() -> None:
    assert not is_walking_skeleton(None, "item-a")
    assert not is_walking_skeleton(None, "")


@pytest.mark.req("REQ-27")
def test_each_programme_keeps_one_record_and_an_unscoped_item_has_its_own_key() -> None:
    assert skeleton_programme("mandate-sandbox") == "mandate-sandbox"
    assert skeleton_programme(None) == UNSCOPED_PROGRAMME
    assert skeleton_programme("") == UNSCOPED_PROGRAMME


@pytest.mark.req("REQ-27")
def test_a_pull_request_is_keyed_by_repository_and_number() -> None:
    assert readiness_key(PullRequestRef(repo="mandate-sandbox-meta", number=12)) == (
        "mandate-sandbox-meta#12"
    )
