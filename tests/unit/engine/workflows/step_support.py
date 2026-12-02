"""A small delivery contract for the unit tests that read one."""

from src.engine.workflows.contract_rules import parse_contract
from src.models.contract_models import DeliveryContract

CONTRACT_TEXT = """
id: sdd-delivery
version: 3
workflow: workflow.yaml
blocks: [step, gate, stop]
roles:
  core: [product-manager, tech-lead]
  deciders: [intent-decider]
kinds: [initiative]
attributes: [docs]
merge_gates:
  prd: {class: intent, merge: meta-into-develop, decider: intent-decider}
artifacts:
  outline: {role: meta, path: "docs/outline/{id}.md"}
  prd: {role: meta, path: "docs/prd/{id}.md"}
derived_labels: {gates: [approved], kind_prefix: kind/, attr_prefix: attr/, hold: hold}
records:
  attestation:
    location: approve-review-body
    format: yaml
    top-level-key: attestation
    extra-keys: closed
    fields: [gate]
    digest: {algorithm: sha256, encoding: hex}
stamp: {fields: [skill]}
"""


def contract() -> DeliveryContract:
    return parse_contract(CONTRACT_TEXT)
