"""The hiring manifest per pin: validated at load, checked against its pin, hashed with every file
it names (HIR-01)."""

from pathlib import Path

import pytest
import yaml

from src.engine.hiring.manifest_rules import (
    MANIFEST_FILE,
    ManifestRefusedError,
    check_manifest,
    load_manifest,
    manifest_refusals,
    parse_manifest,
)
from src.engine.pin.pin_reader import read_pin
from src.models.hiring_models import ConnectionKeyType, LoadedManifest
from src.models.pin_models import Pin
from tests._helpers.pin_content import PIN_COMMIT, PIN_TAG, pin_file

_PIN_DIR = Path(__file__).resolve().parents[2] / "config" / "pins" / PIN_TAG


def _texts(manifest_text: str) -> dict[str, str]:
    manifest = parse_manifest(manifest_text)
    return {path: (_PIN_DIR / path).read_text(encoding="utf-8") for path in manifest.files()}


def _manifest_text() -> str:
    return (_PIN_DIR / MANIFEST_FILE).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def pin() -> Pin:
    return read_pin(
        PIN_TAG, PIN_COMMIT, pin_file("workflow.yaml"), pin_file("delivery-contract.yaml")
    )


@pytest.fixture(scope="module")
def loaded() -> LoadedManifest:
    text = _manifest_text()
    return load_manifest(text, _texts(text))


@pytest.mark.req("HIR-01")
def test_the_rc7_manifest_loads_and_fits_its_pin(loaded: LoadedManifest, pin: Pin) -> None:
    check_manifest(loaded.manifest, pin)
    personas = loaded.manifest.personas
    assert len(personas) == 10
    assert personas["product-manager"].skills == ("write-outline", "write-prd")
    assert personas["product-manager"].tools.mandate == ("handoff", "ask")
    assert personas["delivery-coordinator"].reports_to is None
    assert {p.model for p in personas.values()} == {"claude-haiku-5-5"}
    assert {ConnectionKeyType.MANDATE.value, ConnectionKeyType.GITHUB_READ.value} == {
        "mandate",
        "github-read",
    }


@pytest.mark.req("HIR-01")
def test_the_hash_changes_with_any_named_file(loaded: LoadedManifest) -> None:
    text = _manifest_text()
    texts = _texts(text)
    assert load_manifest(text, texts).manifest_hash == loaded.manifest_hash
    changed = {**texts, "overrides/shared.md": texts["overrides/shared.md"] + "\nmore\n"}
    assert load_manifest(text, changed).manifest_hash != loaded.manifest_hash
    assert load_manifest(text + "\n# comment\n", texts).manifest_hash != loaded.manifest_hash


def test_a_missing_named_file_is_refused() -> None:
    text = _manifest_text()
    texts = _texts(text)
    del texts["personas/engineer.md"]
    with pytest.raises(ManifestRefusedError, match="personas/engineer.md"):
        load_manifest(text, texts)


def _edited(edit: str, value: object) -> str:
    data = yaml.safe_load(_manifest_text())
    persona, field = edit.split(".")
    data["personas"][persona][field] = value
    return yaml.safe_dump(data)


@pytest.mark.parametrize(
    ("edit", "value", "cause"),
    [
        ("engineer.reports_to", "nobody", "who is not hired"),
        ("engineer.model", "claude-opus-5-5", "names model"),
        ("delivery-coordinator.reports_to", "engineer", "cycle"),
        ("engineer.tools", {"mandate": ["merge_everything"]}, "not a Mandate tool"),
        ("engineer.unknown_key", True, "Extra inputs"),
        ("engineer.tools", {"mandate": ["handoff"]}, "holds the ask tool"),
        ("architect.tools", {"mandate": ["ask"]}, "holds the ask tool"),
    ],
)
def test_a_persona_that_does_not_hold_together_is_refused(
    edit: str, value: object, cause: str
) -> None:
    with pytest.raises(ManifestRefusedError, match=cause):
        parse_manifest(_edited(edit, value))


def test_a_skill_or_role_the_pin_does_not_have_is_refused(pin: Pin) -> None:
    manifest = parse_manifest(_edited("engineer.skills", ["write-poetry"]))
    assert any("write-poetry" in cause for cause in manifest_refusals(manifest, pin))
    manifest = parse_manifest(_edited("engineer.contract_role", "astronaut"))
    assert any("astronaut" in cause for cause in manifest_refusals(manifest, pin))
