"""Refuse-to-sign, the attestation comparison and the labels after signing (design 5.4 steps 3,
6 and 7; sign-gate NN3, NN4, NN13; section 10)."""

import pytest

from src.engine.gates.merge_gate_rules import (
    attestation_differences,
    attestation_field_problem,
    labels_after_signing,
    sign_refusals,
)
from src.models.contract_models import DerivedLabels
from src.models.merge_gate_models import LabelChange, SignCandidate
from tests.unit.engine.gates.merge_gate_support import PIN, record

CONTRACT = PIN.contract
READY = SignCandidate(is_draft=False, labels=(), authors=frozenset({"pm-agent"}), decider="hop")


@pytest.mark.req("REQ-63")
def test_a_ready_pull_request_by_others_without_hold_may_be_signed() -> None:
    assert sign_refusals(CONTRACT, READY) == ()


@pytest.mark.req("REQ-63")
@pytest.mark.parametrize(
    "change",
    [
        {"is_draft": True},
        {"authors": frozenset({"pm-agent", "hop"})},
        {"authors": frozenset({"pm-agent", "HoP"})},
        {"authors": frozenset[str]()},
        {"labels": ("hold",)},
    ],
)
def test_a_draft_an_author_deciding_or_hold_refuses_the_sign(change: dict[str, object]) -> None:
    assert len(sign_refusals(CONTRACT, READY.model_copy(update=change))) == 1


@pytest.mark.req("REQ-63")
def test_the_re_run_may_differ_from_the_signed_record_only_in_the_model() -> None:
    assert attestation_differences(record(model="opus"), record(model="<placeholder>")) == ()
    assert attestation_differences(record(digest="e" * 64), record()) == (
        "digests differs from the re-run",
    )
    assert attestation_differences(record(role="design-decider"), record()) == (
        "stamp differs from the re-run",
    )


@pytest.mark.req("REQ-63")
def test_the_re_runs_paths_are_the_reference_not_the_signed_list() -> None:
    signed = record()
    extra = signed.model_copy(update={"artifact_paths": [*signed.artifact_paths, "docs/x.md"]})
    assert attestation_differences(extra, signed) == ("artifact-paths differs from the re-run",)
    uneven = signed.model_copy(update={"artifact_paths": [*signed.artifact_paths, "docs/x.md"]})
    assert "the re-run's digests do not follow exactly its artifact-paths" in (
        attestation_differences(uneven, uneven)
    )


@pytest.mark.req("REQ-63")
def test_the_record_must_have_exactly_the_contracts_attestation_fields() -> None:
    assert attestation_field_problem(CONTRACT, record()) is None
    fields = CONTRACT.records.attestation.fields
    grown = CONTRACT.records.attestation.model_copy(update={"fields": (*fields, "signer")})
    records = CONTRACT.records.model_copy(update={"attestation": grown})
    assert attestation_field_problem(CONTRACT.model_copy(update={"records": records}), record())


@pytest.mark.req("REQ-42")
def test_signing_adds_approved_and_removes_revised_and_stale_from_github_labels() -> None:
    change = labels_after_signing(CONTRACT, "prd", ("prd/revised", "prd/stale", "kind/initiative"))
    assert change == LabelChange(add=("prd/approved",), remove=("prd/revised", "prd/stale"))
    assert labels_after_signing(CONTRACT, "spec", ("spec/approved",)) == LabelChange(
        add=(), remove=()
    )


@pytest.mark.req("REQ-42")
def test_a_gate_without_its_labels_or_unknown_label_states_is_refused() -> None:
    assert isinstance(labels_after_signing(CONTRACT, "outline", ()), str)
    odd = DerivedLabels(
        gates=("approved", "revised"), kind_prefix="kind/", attr_prefix="attr/", hold="hold"
    )
    assert isinstance(
        labels_after_signing(CONTRACT.model_copy(update={"derived_labels": odd}), "prd", ()), str
    )
