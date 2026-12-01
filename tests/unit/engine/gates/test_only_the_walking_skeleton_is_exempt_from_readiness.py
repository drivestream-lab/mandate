"""Only the work item the ledger shows intake created first for a programme is the walking
skeleton and exempt from readiness; every other work item needs a finished readiness stage."""

import pytest

from src.engine.gates.readiness_rules import (
    intake_section,
    is_walking_skeleton,
    readiness_key,
)
from src.models.gate_models import PullRequestRef


@pytest.mark.req("REQ-27")
def test_the_first_created_work_item_is_the_skeleton_and_no_other() -> None:
    assert is_walking_skeleton(["a", "b"], "a")
    assert not is_walking_skeleton(["a", "b"], "b")
    assert not is_walking_skeleton(["a"], "A")


@pytest.mark.req("REQ-27")
def test_with_nothing_created_no_work_item_is_the_skeleton() -> None:
    assert not is_walking_skeleton([], "a")
    assert not is_walking_skeleton([], "")


@pytest.mark.req("REQ-27")
def test_the_programmes_records_and_pull_requests_are_named_by_rule() -> None:
    assert intake_section("mandate-sandbox") == "outline-intake mandate-sandbox"
    assert readiness_key(PullRequestRef(repo="mandate-sandbox-meta", number=12)) == (
        "mandate-sandbox-meta#12"
    )
