"""A contract lacking what rc.5 gives the PRD lane is refused, with each cause named."""

import pytest

from src.engine.workflows.contract_rules import contract_refusals, parse_contract, parse_workflow

pytestmark = [pytest.mark.req("REQ-22"), pytest.mark.req("REQ-32"), pytest.mark.req("REQ-123")]

_CONTRACT = """
id: sdd-delivery
version: 3
workflow: workflow.yaml
blocks: [step, gate, stop]
roles:
  core: [product-manager]
  deciders: [intent-decider]
kinds: [initiative]
attributes: [docs]
merge_gates:
  prd: {class: intent, merge: meta-into-develop, decider: intent-decider}
derived_labels: {gates: [approved], kind_prefix: kind/, attr_prefix: attr/, hold: hold}
artifacts:
  prd: {role: meta, path: "docs/prd/{id}.md", lifecycle: walk-time, drop-at: closure}
  prd-candidate:
    {role: meta, path: "docs/prd/{id}/{n}.md", lifecycle: walk-time, drop-at: promote, n-max: 4}
  readiness-report:
    {role: meta, path: "docs/readiness/{id}/report.md", lifecycle: walk-time, drop-at: prd-gate}
  question-log:
    {role: meta, path: "docs/readiness/{id}/questions.md", lifecycle: walk-time, drop-at: prd-gate}
close:
  skill: sign-gate
  purge-command: false
  fold-from: tests
  fold-into: domain-tests
  area-field: area
  area-default: core
  drop:
    promote: [prd-candidate]
    prd-gate: [readiness-report, question-log]
records:
  attestation:
    location: approve-review-body
    format: yaml
    top-level-key: attestation
    extra-keys: closed
    fields: [gate]
    digest: {algorithm: sha256, encoding: hex}
  question:
    fields: [question, scenario, example, recommendation, options, raiser, blocks, answer, round]
stamp: {fields: [skill]}
"""

_WORKFLOW = """
id: sdd-delivery
contract: sdd-delivery/v3
entrypoints: {meta-pm: write-prd}
nodes:
  write-prd: {type: skill, produces: [prd], outcomes: {pass: prd-pr-action}}
  prd-pr-action:
    type: external-action
    owner: product
    forge: {action: open_draft_pr, draft: false, apply_labels: [prd/revised], requires: [title]}
    outcomes: {pass: stop}
  stop: {type: stop, reason: recorded}
kinds:
  initiative:
    graph:
      - {block: step}
"""


def _refusals(contract: str = _CONTRACT, workflow: str = _WORKFLOW) -> tuple[str, ...]:
    return contract_refusals(parse_contract(contract), parse_workflow(workflow), "sdd-delivery/v3")


def _without(text: str, fragment: str) -> str:
    assert fragment in text
    return text.replace(fragment, "", 1)


def test_a_contract_with_the_rc5_prd_lane_has_no_refusal() -> None:
    assert _refusals() == ()


def test_an_artifact_with_no_lifetime_and_a_walk_time_paper_with_no_drop_are_named() -> None:
    contract = _without(_CONTRACT, "lifecycle: walk-time, drop-at: closure")
    contract = contract.replace(
        "lifecycle: walk-time, drop-at: prd-gate}\nclose", "lifecycle: walk-time}\nclose"
    )
    refusals = _refusals(contract)
    assert "artifact prd has no lifetime setting" in refusals
    assert "walk-time artifact question-log has no drop-at" in refusals


def test_a_contract_with_no_prd_candidate_or_no_limit_on_candidates_is_refused() -> None:
    no_limit = _without(_CONTRACT, ", n-max: 4")
    assert "prd-candidate has no n-max" in _refusals(no_limit)
    no_candidate = _CONTRACT.replace("prd-candidate:", "prd-draft:").replace(
        "promote: [prd-candidate]", "promote: [prd-draft]"
    )
    assert "the contract defines no prd-candidate artifact" in _refusals(no_candidate)


def test_a_close_rule_that_drops_a_paper_at_another_gate_than_the_artifact_says_is_refused() -> (
    None
):
    contract = _CONTRACT.replace(
        "prd-gate: [readiness-report, question-log]",
        "prd-gate: [readiness-report]\n    closure: [question-log, ghost]",
    )
    refusals = _refusals(contract)
    assert (
        "close drops question-log at closure, but the artifact says it is dropped at prd-gate"
        in refusals
    )
    assert "close drops ghost at closure, which is not an artifact" in refusals


def test_a_question_record_without_options_is_refused() -> None:
    contract = _CONTRACT.replace("recommendation, options, raiser", "recommendation, raiser")
    assert "the question record has no options field" in _refusals(contract)


def test_a_node_that_asks_for_a_draft_pull_request_is_refused() -> None:
    refusals = _refusals(workflow=_WORKFLOW.replace("draft: false", "draft: true"))
    assert (
        "node prd-pr-action does not ask for a ready pull request (forge draft is not false)"
        in refusals
    )
