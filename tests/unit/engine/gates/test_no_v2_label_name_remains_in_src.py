"""Gate labels are the contract's {gate}/approved|revised|stale; no v2 name is left in src."""

from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[4] / "src"
_V2_NAMES = ("-lgtm", "wave-accepted", "-revised", "-stale")
_READ_ONLY_HOME = "voiding_rules.py"
"""The one module that spells the old names, to read void records made before v3."""


@pytest.mark.req("REQ-42")
def test_no_v2_label_name_is_in_src_except_where_old_void_records_are_read() -> None:
    found: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        if path.name == _READ_ONLY_HOME:
            continue
        text = path.read_text(encoding="utf-8")
        found += [f"{path.relative_to(_SRC)}: {name}" for name in _V2_NAMES if name in text]
    assert found == []
