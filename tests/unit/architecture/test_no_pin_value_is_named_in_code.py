"""Mandate's code names no value the pinned release defines (KD, 4 Dec 2026).

Every node id, outcome, artifact, lane, persona, role, decision kind, kind, merge gate and
manifest action of the rc.6 fixture is read from the pin's own files, and every string constant
in `src/` that is exactly one of them (or a `docs/...` path of the pin's artifacts) is reported.
The sources of truth are the pin's `delivery-contract.yaml` and `workflow.yaml`, the agents'
prompts, and Mandate's forge and policy files; code only names the pin's schema keys.

Two lists keep the test honest:
- ALLOWED: the same word with a meaning that is not the pin's (a Paperclip run state, a ledger
  table), each with its reason. It may grow only with a reason a reviewer can check.
- BASELINE: pin values still named in code on 4 Dec 2026. It may only shrink; W2-T0 takes the
  lane engine's entries to zero.
"""

import ast
import re
from pathlib import Path
from typing import cast

import pytest
import yaml

pytestmark = pytest.mark.req("REQ-23")

_ROOT = Path(__file__).parents[3]
_FIXTURE = _ROOT / "tests" / "fixtures" / "lane-rc6"
_PATH = re.compile(r"docs/(?:prd|readiness|outline|spec|grounding)\b")

ALLOWED: dict[tuple[str, str], str] = {
    ("business_services/context/context_level0_service.py", "interface"): (
        "a source-code keyword the context search looks for, not the decision kind"
    ),
    ("engine/gates/non_merge_rules.py", "decision"): "part of a sentence in a refusal message",
    ("database/postgres/repository/ledger/ledger_repository.py", "decision"): (
        "the ledger's entry type, not the contract's decision artifact"
    ),
    ("models/ledger_models.py", "decision"): "the ledger's entry type",
    ("models/review_decision_models.py", "decision"): "the ledger's entry type",
    ("infra_services/attestation_service.py", "success"): "a GitHub check run's conclusion",
    ("models/signoff_models.py", "success"): "a GitHub commit status state",
    ("engine/gates/unguarded_merge_rules.py", "success"): "a GitHub commit status state",
    ("infra_services/temporal_lane_client_service.py", "failed"): "a Temporal workflow status",
    ("models/paperclip_models.py", "failed"): "a Paperclip run or issue status",
    ("models/fleet_models.py", "failed"): "Mandate's onboarding state",
    ("models/fleet_models.py", "pass"): "Paperclip's adapter test result",
    ("models/lane_models.py", "failed"): "Mandate's own lane status",
    ("business_services/release/evidence_verification_service.py", "pass"): (
        "the result field of Mandate's verify report"
    ),
    ("models/contract_models.py", "stop"): "the pin's schema value for a node type",
    ("engine/workflows/contract_rules.py", "stop"): "the pin's schema value for a graph block type",
    ("business_services/lane/lane_service.py", "failed"): "a word in an on-exhausted message",
}
"""(file relative to src/, literal) -> why this literal is not the pin's value."""

BASELINE_FILE = Path(__file__).with_name("pin_values_in_code_baseline.txt")


def _at(document: object, *path: str) -> object:
    """The value at a path of mapping keys, or an empty mapping where the path stops."""
    value: object = document
    for key in path:
        if not isinstance(value, dict):
            return {}
        value = cast("dict[object, object]", value).get(key, {})
    return value


def _names(value: object) -> set[str]:
    """The keys of a mapping, or the items of a list, that are strings."""
    if isinstance(value, dict):
        return {k for k in cast("dict[object, object]", value) if isinstance(k, str)}
    if isinstance(value, list):
        return {i for i in cast("list[object]", value) if isinstance(i, str)}
    return set()


def _vocabulary() -> set[str]:
    workflow: object = yaml.safe_load((_FIXTURE / "workflow.yaml").read_text())
    contract: object = yaml.safe_load((_FIXTURE / "delivery-contract.yaml").read_text())
    words: set[str] = set()
    for node_id in _names(_at(workflow, "nodes")):
        words.add(node_id)
        words.update(_names(_at(workflow, "nodes", node_id, "outcomes")))
    words.update(_names(_at(contract, "artifacts")))
    for lane_id in _names(_at(contract, "lanes")):
        words.add(lane_id)
        words.update(_names(_at(contract, "lanes", lane_id, "personas")))
    words.update(_names(_at(contract, "decision_kinds")))
    for group in ("core", "deciders", "optional"):
        words.update(_names(_at(contract, "roles", group)))
    words.update(_names(_at(contract, "kinds")))
    words.update(_names(_at(contract, "merge_gates")))
    words.update(_names(_at(contract, "manifest", "vocab", "recommend_action")))
    assert words, "the fixture pin gave no vocabulary"
    return words


def found() -> set[str]:
    """`file:literal` for every string constant in src/ that is a pin value."""
    words = _vocabulary()
    hits: set[str] = set()
    for path in sorted((_ROOT / "src").rglob("*.py")):
        relative = str(path.relative_to(_ROOT / "src"))
        tree = ast.parse(path.read_text("utf-8"))
        docstrings = {
            id(owner.body[0].value)
            for owner in ast.walk(tree)
            if isinstance(owner, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and owner.body
            and isinstance(owner.body[0], ast.Expr)
            and isinstance(owner.body[0].value, ast.Constant)
        }
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            if id(node) in docstrings:
                continue  # documentation may quote the skills it follows
            text = node.value.strip()
            literal = text if text in words else None
            if literal is None and len(text) < 200 and (match := _PATH.search(text)):
                literal = match.group(0)
            if literal is not None and (relative, literal) not in ALLOWED:
                hits.add(f"{relative}:{literal}")
    return hits


def _baseline() -> set[str]:
    lines = BASELINE_FILE.read_text("utf-8").splitlines()
    return {line for line in lines if line.strip() and not line.startswith("#")}


def test_no_new_pin_value_is_named_in_code() -> None:
    new = sorted(found() - _baseline())
    assert not new, "pin values named in code (read them from the pin instead): " + ", ".join(new)


def test_the_baseline_only_shrinks() -> None:
    gone = sorted(_baseline() - found())
    assert not gone, "remove these fixed entries from the baseline: " + ", ".join(gone)
