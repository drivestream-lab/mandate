"""Only the walking skeleton's initiative is exempt from readiness; every other initiative is a
real one whose PRD gate needs a finished readiness stage, looked up by the pull request's key."""

import pytest

from src.engine.gates.readiness_rules import (
    SKELETON_INITIATIVE,
    is_skeleton_initiative,
    readiness_key,
)
from src.models.gate_models import PullRequestRef


@pytest.mark.req("REQ-27")
@pytest.mark.parametrize(
    "initiative", ["follow-feed", "INIT-SKELETON-2", "init-skeleton", "", " INIT-SKELETON"]
)
def test_any_other_initiative_is_not_exempt(initiative: str) -> None:
    assert not is_skeleton_initiative(initiative)


@pytest.mark.req("REQ-27")
def test_the_skeleton_initiative_is_exempt_by_exact_name() -> None:
    assert is_skeleton_initiative(SKELETON_INITIATIVE)


@pytest.mark.req("REQ-27")
def test_a_pull_request_is_keyed_by_repository_and_number() -> None:
    assert readiness_key(PullRequestRef(repo="mandate-sandbox-meta", number=12)) == (
        "mandate-sandbox-meta#12"
    )
