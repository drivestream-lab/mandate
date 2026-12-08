"""No v2 gate label name is spelled anywhere in src: labels come from the pin."""

from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[4] / "src"
_V2_NAMES = ("-lgtm", "wave-accepted", "-revised", "-stale")


@pytest.mark.req("REQ-42")
def test_no_v2_label_name_is_in_src() -> None:
    found: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        found += [f"{path.relative_to(_SRC)}: {name}" for name in _V2_NAMES if name in text]
    assert found == []
