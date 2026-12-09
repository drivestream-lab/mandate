"""The override layer's composition (HIR-02): persona, team practice, shared overrides, then the
persona's own overrides, last so they win."""

from pathlib import Path

import pytest

from src.engine.hiring.manifest_rules import MANIFEST_FILE, load_manifest, parse_manifest
from src.engine.hiring.persona_rules import content_hash, instructions_for
from src.models.hiring_models import LoadedManifest
from tests._helpers.pin_content import PIN_TAG

_PIN_DIR = Path(__file__).resolve().parents[2] / "config" / "pins" / PIN_TAG


@pytest.fixture(scope="module")
def loaded() -> LoadedManifest:
    text = (_PIN_DIR / MANIFEST_FILE).read_text(encoding="utf-8")
    files = parse_manifest(text).files()
    return load_manifest(text, {p: (_PIN_DIR / p).read_text(encoding="utf-8") for p in files})


@pytest.mark.req("HIR-02")
def test_overrides_come_last_and_in_order(loaded: LoadedManifest) -> None:
    text = instructions_for(loaded, "senior-product-manager")
    persona = text.index("# Senior Product Manager")
    practice = text.index("# How this team works")
    shared = text.index("# Mandate's overrides")
    owner = text.index("## Answering as an owner")
    assert persona < practice < shared < owner


def test_a_persona_without_own_overrides_gets_the_shared_ones(loaded: LoadedManifest) -> None:
    text = instructions_for(loaded, "engineer")
    assert "# Mandate's overrides" in text
    assert "## Answering as an owner" not in text
    assert content_hash(text) == content_hash(instructions_for(loaded, "engineer"))


@pytest.mark.req("HIR-02")
def test_the_prd_lane_overrides_reach_only_their_personas(loaded: LoadedManifest) -> None:
    writer = instructions_for(loaded, "product-manager")
    reviewer = instructions_for(loaded, "product-reviewer")
    assert writer.index("# Mandate's overrides") < writer.index("## Promoting a candidate")
    assert "## Owner decisions not yet put to the owner" not in writer
    assert reviewer.index("# Mandate's overrides") < reviewer.index(
        "## Owner decisions not yet put to the owner"
    )
    assert "## Promoting a candidate" not in reviewer
