"""mandate/gate-decision on H' (design 5.5, section 10): every condition, failing closed."""

import pytest

from src.engine.gates.merge_gate_rules import gate_decision_verdict
from src.models.merge_gate_models import (
    GateConditionType,
    DropEntry,
    GateDecisionFacts,
    SpecUpstream,
)
from src.models.pin_script_models import AttestUpstream, CheckVerdictType
from src.models.reviewers_models import ChangedFiles
from src.models.signoff_models import ReviewStateType
from tests.unit.engine.gates.merge_gate_support import (
    H,
    ITEM,
    PIN,
    approve,
    check,
    facts,
    record,
)

pytestmark = pytest.mark.req("REQ-63")

OTHER = "3" * 40


def failed(given: GateDecisionFacts) -> set[GateConditionType]:
    return {failure.condition for failure in gate_decision_verdict(PIN, given).failures}


def test_a_signed_prd_gate_with_every_condition_held_passes() -> None:
    assert gate_decision_verdict(PIN, facts()).passed


@pytest.mark.req("REQ-121")
def test_the_hold_label_fails_the_check() -> None:
    # The hold journey's case: a signed gate that otherwise passes fails while hold is on.
    verdict = gate_decision_verdict(PIN, facts(labels=("hold", "prd/approved")))
    assert not verdict.passed
    assert [f.condition for f in verdict.failures] == [GateConditionType.HOLD]


@pytest.mark.req("REQ-121")
def test_a_blocking_path_needs_its_own_deciders_attestation() -> None:
    # The REVIEWERS journeys' case: a prd gate signed by its intent decider does not meet the
    # blocking .github/workflows/ line (release-decider), and a gate nobody signed meets none.
    workflows = ChangedFiles(
        paths=(f"docs/prd/{ITEM}.md", ".github/workflows/ci.yml"), complete=True
    )
    verdict = gate_decision_verdict(PIN, facts(changed=workflows))
    reviewers = [f.reason for f in verdict.failures if f.condition is GateConditionType.REVIEWERS]
    assert len(reviewers) == 1 and ".github/workflows/" in reviewers[0]
    unsigned = [f.reason for f in gate_decision_verdict(PIN, facts(reviews=())).failures]
    assert any("docs/prd/" in reason for reason in unsigned)


def test_empty_reviewers_fails() -> None:
    empty = facts().reviewers.model_copy(update={"entries": ()})
    assert GateConditionType.REVIEWERS in failed(facts(reviewers=empty))


@pytest.mark.parametrize(
    ("reviews", "why"),
    [
        ((), "no Approve"),
        ((approve(reviewer="mandate-test-2[bot]"),), "the forge App is not the gate App"),
        ((approve(state=ReviewStateType.DISMISSED),), "dismissed"),
        ((approve(), approve(state=ReviewStateType.DISMISSED, review_id=11)), "later dismissal"),
        ((approve(commit=H),), "on another head"),
        ((approve(record(gate="spec")),), "for another gate"),
        ((approve(record(role="design-decider")),), "not the gate's decider"),
    ],
)
def test_only_the_gate_apps_standing_approve_on_the_head_counts(
    reviews: tuple[object, ...], why: str
) -> None:
    assert GateConditionType.GATE_APPROVE in failed(facts(reviews=reviews)), why


def test_an_approve_without_an_attestation_fails() -> None:
    bare = approve().model_copy(update={"attestation": None})
    assert GateConditionType.GATE_APPROVE in failed(facts(reviews=(bare,)))


def test_a_re_attest_that_differs_or_is_missing_fails() -> None:
    assert GateConditionType.RE_ATTEST in failed(facts(re_attest=None))
    assert GateConditionType.RE_ATTEST in failed(facts(re_attest=record(digest="e" * 64)))


def test_the_facts_head_must_be_the_parent_and_pass_check_py() -> None:
    assert GateConditionType.FACTS_HEAD in failed(facts(head_parent=OTHER))
    assert GateConditionType.FACTS_HEAD in failed(facts(facts_check=None))
    assert GateConditionType.FACTS_HEAD in failed(facts(facts_check=check(CheckVerdictType.FAIL)))
    assert GateConditionType.FACTS_HEAD in failed(facts(facts_check=check(node="spec")))


def test_reviewers_must_be_read_from_the_base_branch() -> None:
    from_head = facts().reviewers.model_copy(update={"read_from": "prd/INIT-7"})
    assert GateConditionType.REVIEWERS in failed(facts(reviewers=from_head))


def test_a_path_outside_the_pins_paths_or_an_incomplete_list_fails() -> None:
    wider = ChangedFiles(paths=(f"docs/prd/{ITEM}.md", "src/app.py"), complete=True)
    assert GateConditionType.DIFF_SCOPE in failed(facts(changed=wider))
    partial = ChangedFiles(paths=(f"docs/prd/{ITEM}.md",), complete=False)
    assert GateConditionType.DIFF_SCOPE in failed(facts(changed=partial))


def test_a_drop_the_caller_widens_does_not_widen_the_scope() -> None:
    src = ChangedFiles(paths=("src/x.py",), complete=True)
    widened = facts(drop=(DropEntry(path="src/", is_symlink=False),), changed=src)
    assert GateConditionType.DIFF_SCOPE in failed(widened)
    printed = widened.model_copy(update={"facts_check": check(drop=("src/",))})
    assert GateConditionType.DIFF_SCOPE in failed(printed)


def test_the_base_and_repo_role_are_the_gates_merge_roles() -> None:
    assert GateConditionType.WRONG_BRANCH in failed(facts(base_ref="main"))
    assert GateConditionType.WRONG_BRANCH in failed(facts(base_ref="feature/x"))
    service = facts().reviewers.model_copy(update={"repo_role": "service"})
    assert GateConditionType.WRONG_BRANCH in failed(facts(reviewers=service))
    assert GateConditionType.WRONG_BRANCH in failed(facts(gate="release"))


def test_an_unknown_gate_fails() -> None:
    assert failed(facts(gate="outline")) == {GateConditionType.UNKNOWN_GATE}


META = "drivestream-lab/mandate-sandbox-meta"
PRD_HEAD = "4" * 40


def spec_facts(upstream: SpecUpstream | None, named: str = META) -> GateDecisionFacts:
    signed = record(gate="spec", role="design-decider").model_copy(
        update={
            "upstream_heads": [
                AttestUpstream.model_validate({"repo": named, "pull-request": 4, "head": PRD_HEAD})
            ]
        }
    )
    return facts(gate="spec", reviews=(approve(signed),), re_attest=signed, upstream=upstream)


def test_the_spec_gates_upstream_is_the_merged_prd_at_its_attested_head() -> None:
    good = SpecUpstream(
        prd_source_repo=META, pull_request=4, merged=True, latest_attested_head=PRD_HEAD
    )
    assert GateConditionType.UPSTREAM not in failed(spec_facts(good))
    for bad in (
        None,
        good.model_copy(update={"merged": False}),
        good.model_copy(update={"pull_request": 9}),
        good.model_copy(update={"latest_attested_head": OTHER}),
        good.model_copy(update={"latest_attested_head": None}),
    ):
        assert GateConditionType.UPSTREAM in failed(spec_facts(bad))
    assert GateConditionType.UPSTREAM in failed(spec_facts(good, named="drivestream-lab/other"))


EVIL = "src/evil.py"
SPEC = f"docs/spec/{ITEM}/spec.md"
ADR = "docs/adr/adr-0001-use-postgres.md"


def scope_failures(given: GateDecisionFacts) -> list[str]:
    verdict = gate_decision_verdict(PIN, given)
    return [f.reason for f in verdict.failures if f.condition is GateConditionType.DIFF_SCOPE]


def test_an_attested_path_outside_the_prd_gates_artifacts_fails_by_name() -> None:
    paths = (f"docs/prd/{ITEM}.md", EVIL)
    signed = record(paths=paths)
    widened = facts(
        reviews=(approve(signed),),
        re_attest=signed,
        changed=ChangedFiles(paths=(f"docs/prd/{ITEM}.md", EVIL), complete=True),
    )
    assert f"attested path {EVIL} is outside the gate's artifacts" in scope_failures(widened)


def spec_gate(paths: tuple[str, ...], changed: tuple[str, ...]) -> GateDecisionFacts:
    signed = record(gate="spec", role="design-decider", paths=paths)
    return facts(
        gate="spec",
        reviews=(approve(signed),),
        re_attest=signed,
        facts_check=check(node="spec", drop=()),
        drop=(),
        adr_dir="docs/adr",
        reviewers=facts().reviewers.model_copy(update={"repo_role": "service"}),
        changed=ChangedFiles(paths=changed, complete=True),
    )


def test_at_spec_only_adrs_under_the_declared_directory_join_the_scope() -> None:
    assert scope_failures(spec_gate((SPEC, ADR), (SPEC, ADR))) == []
    widened = scope_failures(spec_gate((SPEC, ADR, EVIL), (SPEC, ADR, EVIL)))
    assert f"attested path {EVIL} is outside the gate's artifacts" in widened
    elsewhere = "docs/other/adr-0002-x.md"
    assert scope_failures(spec_gate((SPEC, elsewhere), (SPEC, elsewhere)))
    no_dir = spec_gate((SPEC, ADR), (SPEC, ADR)).model_copy(update={"adr_dir": None})
    assert scope_failures(no_dir)


@pytest.mark.parametrize(
    "path",
    [f"docs/migration/{ITEM}.md", f"docs/incident/{ITEM}.md", f"tests/acceptance/{ITEM}/t.py"],
)
def test_the_spec_scope_is_the_gates_artifacts_not_every_service_paper(path: str) -> None:
    assert scope_failures(spec_gate((SPEC,), (SPEC, path)))


def test_the_prd_scope_leaves_out_a_spike_finding() -> None:
    spike = ChangedFiles(paths=(f"docs/prd/{ITEM}.md", f"docs/spike/{ITEM}.md"), complete=True)
    assert scope_failures(facts(changed=spike))


@pytest.mark.parametrize(
    "path",
    [
        f"docs/prd/{ITEM}/../../../{EVIL}",
        f"/docs/prd/{ITEM}/1.md",
        f"docs/prd/{ITEM}\\1.md",
        f"docs/prd/{ITEM}//1.md",
        f"docs/prd/{ITEM}/\x071.md",
    ],
)
def test_an_attested_path_that_is_not_safe_fails_by_name(path: str) -> None:
    paths = (f"docs/prd/{ITEM}.md", path)
    signed = record(paths=paths)
    escaped = facts(
        reviews=(approve(signed),),
        re_attest=signed,
        changed=ChangedFiles(paths=(f"docs/prd/{ITEM}.md", EVIL), complete=True),
    )
    failures = scope_failures(escaped)
    assert any(reason.startswith("attested path ") for reason in failures), failures
    assert f"{EVIL} is outside the gate's includable and drop paths" in failures
