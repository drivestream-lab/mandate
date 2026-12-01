"""A check built without the REVIEWERS service answers a failure under the mandate profile."""

import pytest

from src.engine.gates.reviewers_rules import unwired_failure
from src.models.reviewers_models import EnforcementProfileType


@pytest.mark.req("REQ-121")
def test_the_mandate_profile_never_skips_reviewers() -> None:
    reason = unwired_failure(EnforcementProfileType.MANDATE)
    assert reason is not None and "REVIEWERS cannot be enforced" in reason


@pytest.mark.req("REQ-121")
def test_only_the_github_profile_leaves_reviewers_to_github() -> None:
    assert unwired_failure(EnforcementProfileType.GITHUB) is None
