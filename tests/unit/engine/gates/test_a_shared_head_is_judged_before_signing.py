"""Another open pull request into a governed branch on the same commit blocks the sign, and the
governed branches are the pin's branch roles, never a fixed pair."""

import pytest

from src.engine.gates.gate_decision_rules import sharing_pulls, sharing_reason
from src.engine.gates.merge_gate_rules import governed_branches
from src.models.gate_models import PullRequestRef
from src.models.signoff_models import OpenPull
from tests.unit.engine.gates.merge_gate_support import PIN

_HEAD = "a" * 40


def _open(number: int, head: str, base: str = "develop") -> OpenPull:
    return OpenPull(ref=PullRequestRef(repo="r", number=number), base_ref=base, head_sha=head)


@pytest.mark.req("REQ-63")
def test_only_another_governed_pull_request_on_the_same_commit_shares_the_head() -> None:
    own = PullRequestRef(repo="r", number=1)
    governed = governed_branches(PIN.contract)
    candidates = [
        _open(1, _HEAD),
        _open(2, _HEAD),
        _open(3, "b" * 40),
        _open(4, _HEAD, "feature/x"),
        _open(5, _HEAD, "main"),
    ]
    shared = sharing_pulls(candidates, _HEAD, own, governed)
    assert [pull.ref.number for pull in shared] == [2, 5]
    assert "#2" in sharing_reason(shared)
    assert sharing_pulls([_open(1, _HEAD)], _HEAD, own, governed) == ()


@pytest.mark.req("REQ-63")
def test_the_governed_branches_are_each_branch_role_a_merge_gate_merges_into() -> None:
    contract = PIN.contract
    assert governed_branches(contract) == {
        contract.branches.roles[role].default for role in ("integration", "release")
    }
    assert (
        sharing_pulls(
            [_open(2, _HEAD, "main")],
            _HEAD,
            PullRequestRef(repo="r", number=1),
            frozenset({"develop"}),
        )
        == ()
    )
