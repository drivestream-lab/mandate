"""A small contract and workflow for the step rules' tests."""

from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.contract_models import DeliveryContract, WorkflowDefinition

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

WORKFLOW_TEXT = """
id: sdd-delivery
contract: sdd-delivery/v3
entrypoints: {meta-pm: write-outline}
nodes:
  write-outline:
    type: skill
    produces: [outline]
    outcomes: {pass: prd, failed: stop}
  prd:
    type: gate
    decider: intent-decider
    outcomes: {pass: write-prd, failed: stop}
  write-prd:
    type: skill
    produces: [prd]
    outcomes: {pass: pr-action, findings: write-prd, failed: stop}
  pr-action:
    type: external-action
    owner: product
    outcomes: {pass: stop}
  stop: {type: stop, reason: recorded}
kinds:
  initiative:
    graph:
      - {block: step}
"""

ROLE_SKILLS: dict[str, tuple[str, ...]] = {
    "product-manager": ("write-outline", "write-prd"),
    "tech-lead": ("write-spec",),
}


def contract() -> DeliveryContract:
    return parse_contract(CONTRACT_TEXT)


def workflow(text: str = WORKFLOW_TEXT) -> WorkflowDefinition:
    return parse_workflow(text)
