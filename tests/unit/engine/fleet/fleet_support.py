"""The pinned PM lane (prayog-skills v3.0.0-rc.5), a catalogue and the personas, for the fleet rules."""

from pathlib import Path

import yaml

from src.engine.fleet.lane_rules import HarnessProfile, derive_lane
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.fleet_models import Catalogue, Lane
from src.models.role_models import ContractRoles

ROOT = Path(__file__).resolve().parents[4]

CONTRACT_TEXT = """
id: sdd-delivery
version: 3
workflow: workflow.yaml
blocks: [step, review, gate, stop]
roles:
  core: [product-manager, tech-lead]
  deciders: [intent-decider, design-decider]
kinds: [initiative, spike]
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
nodes: {}
kinds:
  initiative:
    graph:
      - {block: step, skill: write-outline, role: product-manager, produces: [outline], next: outline}
      - {block: gate, id: outline, class: intent, blocking: false, decider: intent-decider, next: write-prd}
      - {block: step, skill: write-prd, role: product-manager, produces: [prd], next: run-readiness}
      - {block: review, skill: run-readiness, role: product-manager, answers: product-manager, next: prd}
      - {block: gate, id: prd, class: intent, blocking: true, decider: intent-decider, skill: sign-gate, merge: meta-into-develop, next: per-repo}
      - {block: step, skill: write-spec, role: tech-lead, next: spec}
      - {block: gate, id: spec, class: design, blocking: true, decider: design-decider, skill: sign-gate, merge: service-into-develop}
  spike:
    graph:
      - {block: review, skill: triage-item, role: product-manager, next: spike-record}
      - {block: gate, id: spike-record, class: intent, blocking: false, decider: intent-decider, skill: sign-gate, next: stop}
      - {block: stop, id: stop, reason: spike-complete}
"""

ROLES = ContractRoles(
    core=("product-manager", "tech-lead"), deciders=("intent-decider", "design-decider")
)
PROFILE = HarnessProfile(
    profile="meta-pm",
    requirements_skills=("write-outline", "write-prd", "run-readiness", "sign-gate", "triage-item"),
)
PINNED_SKILLS = frozenset(PROFILE.requirements_skills)


def lane() -> Lane:
    return derive_lane(parse_contract(CONTRACT_TEXT), parse_workflow(WORKFLOW_TEXT), "meta-pm")


def catalogue_text() -> str:
    return (ROOT / "fleet" / "catalogue.yaml").read_text(encoding="utf-8")


def catalogue() -> Catalogue:
    return Catalogue.model_validate(yaml.safe_load(catalogue_text()))


def personas() -> dict[str, str]:
    return {
        f"personas/{path.relative_to(ROOT / 'personas')}": path.read_text(encoding="utf-8")
        for path in sorted(
            [*(ROOT / "personas").glob("*.md"), *(ROOT / "personas").glob("shared/*.md")]
        )
    }
