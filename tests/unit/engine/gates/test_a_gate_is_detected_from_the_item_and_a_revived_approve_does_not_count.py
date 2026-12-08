"""Gate detection from the ledger item, the revived-Approve rule, the threshold refusal, the
profile check and the ADR directory from the lock (design w2-r6b-gate-wiring 3.7, 3.8, 3.13)."""

import pytest

from src.engine.gates.merge_gate_rules import (
    detect_gates,
    gate_decision_verdict,
    governed_branches,
    merge_gate_decider,
    profile_adr_dir,
)
from src.engine.workflows.contract_rules import parse_lock
from src.models.contract_models import LockProfile, PinnedLock
from src.models.merge_gate_models import GateConditionType, PushScan, SignEntry, TimelineEvent
from src.models.reviewers_models import ChangedFiles
from tests.unit.engine.gates.merge_gate_support import (
    APPROVED_AT,
    H,
    H_PRIME,
    ITEM,
    PIN,
    approve,
    facts,
    record,
)

pytestmark = pytest.mark.req("REQ-63")

VISITS = {"prd-pr-action": 1}
BRANCH = f"initiative/{ITEM}"


def failed(given: object) -> set[GateConditionType]:
    from src.models.merge_gate_models import GateDecisionFacts

    assert isinstance(given, GateDecisionFacts)
    return {f.condition for f in gate_decision_verdict(PIN, given).failures}


def test_the_prd_gate_is_the_one_gate_of_an_item_whose_pr_step_ran_and_merges_into_develop() -> (
    None
):
    assert detect_gates(PIN, "develop", BRANCH, VISITS) == ("prd",)


@pytest.mark.parametrize(
    ("base", "branch", "visits"),
    [
        ("develop", BRANCH, {}),  # no step opened a pull request
        ("develop", BRANCH, None),  # no ledger item at all
        ("main", BRANCH, VISITS),  # the gate does not merge into this base
        ("develop", f"person/{ITEM}", VISITS),  # a head branch that is not {kind}/{id}
        ("develop", "initiative/", VISITS),
        ("develop", "no-slash", VISITS),
    ],
)
def test_no_gate_is_detected_when_the_item_the_base_or_the_branch_does_not_fit(
    base: str, branch: str, visits: dict[str, int] | None
) -> None:
    assert detect_gates(PIN, base, branch, visits) == ()


def test_the_governed_branches_and_the_decider_come_from_the_contract() -> None:
    assert "develop" in governed_branches(PIN.contract)
    assert merge_gate_decider(PIN.contract, "prd") == "intent-decider"
    with pytest.raises(ValueError):
        merge_gate_decider(PIN.contract, "nonesuch")


def test_an_approve_the_ledger_never_recorded_does_not_count() -> None:
    assert GateConditionType.APPROVE_REVIVED in failed(facts(sign_entry=None))
    other = SignEntry(review_id=99, head=H_PRIME, current=True)
    assert GateConditionType.APPROVE_REVIVED in failed(facts(sign_entry=other))
    old = SignEntry(review_id=10, head=H_PRIME, current=False)
    assert GateConditionType.APPROVE_REVIVED in failed(facts(sign_entry=old))


def test_a_push_class_event_after_the_approve_means_the_approve_does_not_count() -> None:
    pushed = PushScan(
        events=(TimelineEvent(event_id=5, kind="head_ref_force_pushed", created_at=APPROVED_AT),),
        complete=True,
    )
    assert GateConditionType.APPROVE_REVIVED in failed(facts(pushes_after_approve=pushed))
    assert GateConditionType.APPROVE_REVIVED in failed(
        facts(pushes_after_approve=PushScan(events=(), complete=False))
    )


def test_a_blocking_line_that_needs_more_than_one_approval_is_refused_by_name() -> None:
    base = facts()
    entries = tuple(entry.model_copy(update={"threshold": 2}) for entry in base.reviewers.entries)
    stricter = base.reviewers.model_copy(update={"entries": entries})
    changed = ChangedFiles(paths=(f"docs/prd/{ITEM}.md",), complete=True)
    verdict = gate_decision_verdict(
        PIN, base.model_copy(update={"reviewers": stricter, "changed": changed})
    )
    reasons = [f.reason for f in verdict.failures if f.condition is GateConditionType.REVIEWERS]
    assert any("threshold 2" in reason for reason in reasons)


def test_an_attestation_for_another_profile_fails_the_fields_condition() -> None:
    other = record().model_copy(
        update={"stamp": record().stamp.model_copy(update={"profile": "github"})}
    )
    assert GateConditionType.ATTESTATION_FIELDS in failed(facts(reviews=(approve(other),)))


def test_an_empty_drop_is_signed_on_the_facts_head_itself() -> None:
    same = record().model_copy(update={"head": H, "facts_head": H})
    given = facts(head=H, head_parent="9" * 40, reviews=(approve(same, commit=H),), drop=())
    given = given.model_copy(update={"sign_entry": SignEntry(review_id=10, head=H, current=True)})
    assert GateConditionType.FACTS_HEAD not in failed(given)


def test_the_adr_directory_is_the_locks_for_a_repo_profile_and_none_without_one() -> None:
    lock = PinnedLock(
        contract=PIN.contract.reference,
        generated_from=(),
        profiles={"python-backend": LockProfile(adr_dir="docs/specification/adr")},
    )
    locked = PIN.model_copy(update={"lock": lock})
    assert profile_adr_dir(locked, "python-backend") == "docs/specification/adr"
    assert profile_adr_dir(locked, "meta-pm") is None
    assert profile_adr_dir(locked, None) is None
    assert profile_adr_dir(PIN, "python-backend") is None


def test_a_lock_made_from_another_contract_is_refused() -> None:
    text = '{"contract": "other", "generated_from": [], "profiles": {}}'
    with pytest.raises(ValueError):
        parse_lock(text, PIN.contract)


@pytest.mark.req("REQ-27")
@pytest.mark.req("REQ-29")
@pytest.mark.req("REQ-30")
def test_a_gate_whose_check_at_the_facts_head_does_not_pass_or_is_for_another_item_fails() -> None:
    from src.models.pin_script_models import CheckVerdictType
    from tests.unit.engine.gates.merge_gate_support import check

    assert GateConditionType.FACTS_HEAD in failed(
        facts(facts_check=check(verdict=CheckVerdictType.FAIL))
    )
    assert GateConditionType.FACTS_HEAD in failed(facts(facts_check=check(node="spec")))
    assert GateConditionType.FACTS_HEAD in failed(facts(facts_check=None))
