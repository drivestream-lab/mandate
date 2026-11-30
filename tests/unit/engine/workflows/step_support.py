"""A small contract and workflow for the step rules' tests."""

from hypothesis import strategies as st

from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.engine.workflows.step_rules import StepRefusedError, next_node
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


def contract_with_pull_request_artifacts() -> DeliveryContract:
    """The small contract plus the artifacts the pinned contract keeps outside the repository."""
    extra = (
        "  code-change: {role: service, path: pull-request}\n"
        "  decision: {role: any, path: pull-request}\n"
        "  evidence: {role: service, path: mandate-verify-bundle}\n"
    )
    return parse_contract(CONTRACT_TEXT.replace("derived_labels:", extra + "derived_labels:", 1))


def assert_every_move_lands_on_the_nodes_own_outcome_or_is_refused(
    definition: WorkflowDefinition, node: str, outcome: str
) -> bool:
    """True when the move was accepted. Refusals are checked to be for an undefined outcome."""
    defined = definition.nodes[node].outcomes
    try:
        target = next_node(definition, node, outcome)
    except StepRefusedError:
        assert outcome not in defined
        return False
    assert outcome in defined
    assert target == defined[outcome]
    assert target in definition.nodes
    return True


def moves(definition: WorkflowDefinition) -> st.SearchStrategy[tuple[str, str]]:
    """A node and an outcome: one of that node's own, or arbitrary text."""

    def with_outcome(node: str) -> st.SearchStrategy[tuple[str, str]]:
        own = sorted(definition.nodes[node].outcomes)
        outcome = st.one_of(st.sampled_from(own), st.text(max_size=12)) if own else st.text()
        return st.tuples(st.just(node), outcome)

    return st.sampled_from(sorted(definition.nodes)).flatmap(with_outcome)
