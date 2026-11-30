"""Gate labels are the contract's {gate}/approved|revised|stale; no v2 name is left in src."""

import re
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[4] / "src"
_V2_NAMES = ("-lgtm", "wave-accepted", "-revised", "-stale")
_READ_ONLY_HOME = "voiding_rules.py"
_LEGACY_BLOCK = re.compile(r"^LEGACY_LABELS\b.*?^\}", re.DOTALL | re.MULTILINE)
_ALLOWED = {"impact-map-lgtm", "spec-lgtm", "wave-accepted"}
"""The v2 gate labels W1 used, spelled whole in one constant that only reads old void records."""


@pytest.mark.req("REQ-42")
def test_no_v2_label_name_is_in_src_outside_the_one_read_only_constant() -> None:
    found: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if path.name == _READ_ONLY_HOME:
            text = _LEGACY_BLOCK.sub("", text)
        found += [f"{path.relative_to(_SRC)}: {name}" for name in _V2_NAMES if name in text]
    assert found == []


@pytest.mark.req("REQ-42")
def test_the_read_only_constant_names_exactly_the_v2_labels_w1_used() -> None:
    text = (_SRC / "engine" / "gates" / _READ_ONLY_HOME).read_text(encoding="utf-8")
    block = _LEGACY_BLOCK.search(text)
    assert block is not None
    named = set(re.findall(r'"([a-z-]+(?:-lgtm|-accepted))"', block.group(0)))
    assert named == _ALLOWED
