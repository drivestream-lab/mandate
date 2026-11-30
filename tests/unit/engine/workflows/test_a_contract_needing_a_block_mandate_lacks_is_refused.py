"""A contract that needs a block Mandate cannot run, or is not the pinned one, is refused."""

import pytest

from src.engine.workflows.contract_rules import (
    ContractRefusedError,
    contract_refusals,
    parse_contract,
    parse_workflow,
)

_CONTRACT = """
id: sdd-delivery
version: 3
workflow: workflow.yaml
blocks: [step, gate, {extra}]
kinds: [initiative]
attributes: [docs]
merge_gates:
  prd: {{class: intent, merge: meta-into-develop, decider: intent-decider}}
  spec: {{class: design, merge: service-into-develop, decider: design-decider, upstream: {upstream}}}
artifacts:
  prd: {{role: meta, path: "docs/prd/{{id}}.md"}}
derived_labels: {{gates: [approved], kind_prefix: kind/, attr_prefix: attr/, hold: hold}}
records:
  attestation:
    location: approve-review-body
    format: yaml
    top-level-key: attestation
    extra-keys: closed
    fields: [gate]
    digest: {{algorithm: sha256, encoding: hex}}
stamp: {{fields: [skill]}}
"""
_WORKFLOW = """
id: sdd-delivery
contract: sdd-delivery/v3
kinds:
  initiative:
    graph:
      - {block: step}
      - block: parallel
        body:
          - {block: swarm}
"""


def _refusals(
    extra: str = "stop", upstream: str = "prd", pinned: str = "sdd-delivery/v3"
) -> tuple[str, ...]:
    contract = parse_contract(_CONTRACT.format(extra=extra, upstream=upstream))
    return contract_refusals(contract, parse_workflow(_WORKFLOW), pinned)


def test_a_block_in_the_workflow_that_mandate_lacks_is_named() -> None:
    assert "the contract needs block swarm, which Mandate does not have" in _refusals()


def test_a_block_the_contract_declares_that_mandate_lacks_is_named() -> None:
    assert "the contract needs block saga, which Mandate does not have" in _refusals(extra="saga")


def test_a_contract_for_another_pin_is_refused_with_both_names() -> None:
    assert "the contract at the pinned ref is sdd-delivery/v3, not sdd-delivery/v2" in _refusals(
        pinned="sdd-delivery/v2"
    )


def test_a_gate_with_an_upstream_that_is_not_a_gate_is_refused() -> None:
    assert "merge gate spec has upstream nowhere, which is not a gate" in _refusals(
        upstream="nowhere"
    )


def test_a_contract_missing_a_required_field_does_not_load() -> None:
    with pytest.raises(ContractRefusedError, match="does not load"):
        parse_contract("id: sdd-delivery\n")
