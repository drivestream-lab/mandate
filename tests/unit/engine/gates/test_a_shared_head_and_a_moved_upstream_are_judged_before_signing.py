"""The two checks Mandate makes before signing that are pure rules: another open pull request into
a governed branch on the same commit, and a linked upstream whose head differs from the one the
attestation names."""

import pytest

from src.engine.gates.gate_decision_rules import sharing_pulls, sharing_reason
from src.engine.gates.voiding_rules import changed_upstreams
from src.models.gate_models import PullRequestRef
from src.models.signoff_models import OpenPull, UpstreamHead

_HEAD = "a" * 40


def _open(number: int, head: str, base: str = "develop") -> OpenPull:
    return OpenPull(ref=PullRequestRef(repo="r", number=number), base_ref=base, head_sha=head)


@pytest.mark.req("REQ-63")
def test_only_another_governed_pull_request_on_the_same_commit_shares_the_head() -> None:
    own = PullRequestRef(repo="r", number=1)
    candidates = [
        _open(1, _HEAD),
        _open(2, _HEAD),
        _open(3, "b" * 40),
        _open(4, _HEAD, "feature/x"),
    ]
    shared = sharing_pulls(candidates, _HEAD, own)
    assert [pull.ref.number for pull in shared] == [2]
    assert "#2" in sharing_reason(shared)
    assert sharing_pulls([_open(1, _HEAD)], _HEAD, own) == ()


@pytest.mark.req("REQ-63")
def test_an_upstream_head_other_than_the_attested_one_is_a_change() -> None:
    up = PullRequestRef(repo="r", number=9)
    moved = UpstreamHead(owner="o", upstream=up, head_sha="c" * 40)
    same = UpstreamHead(owner="o", upstream=up, head_sha="d" * 40)
    assert changed_upstreams({"o/r#9": "d" * 40}, [moved]) == (moved,)
    assert changed_upstreams({"o/r#9": "d" * 40}, [same]) == ()
    assert changed_upstreams({}, [same]) == (same,)
