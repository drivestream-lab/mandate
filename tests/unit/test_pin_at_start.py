"""The pin at start (RTE-01, ER-09): the vendored pin files are the locked ones, the deployment
loads them and checks the hiring manifest against them, and a tampered, missing or foreign file
stops the load."""

import shutil
from pathlib import Path

import pytest

from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.pin.pin_service import PinService
from src.configs.base_settings import BaseSettings
from src.engine.pin.pin_lock import LOCK_FILE, check_lock, file_digest, parse_lock
from src.engine.pin.pin_reader import PinRefusedError
from tests._helpers.pin_content import PIN_COMMIT, PIN_DIR, PIN_TAG


def _service(config_dir: Path, monkeypatch: pytest.MonkeyPatch) -> PinService:
    monkeypatch.setenv("HIRING_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("PROGRAMME_NAME", "mandate-sandbox")
    monkeypatch.setenv("PROGRAMME_META_REPO", "mandate-sandbox-meta")
    monkeypatch.setenv("PROGRAMME_PIN", PIN_TAG)
    BaseSettings.clear_instances()
    return PinService(HiringManifestService())


def _copy(tmp_path: Path) -> Path:
    shutil.copytree(PIN_DIR, tmp_path / PIN_TAG)
    return tmp_path / PIN_TAG


@pytest.mark.req("RTE-01")
def test_the_vendored_pin_files_are_the_locked_ones() -> None:
    lock = parse_lock((PIN_DIR / LOCK_FILE).read_text(encoding="utf-8"))
    assert (lock.tag, lock.commit) == (PIN_TAG, PIN_COMMIT)
    for name, digest in lock.files.items():
        assert file_digest((PIN_DIR / name).read_bytes()) == digest, name
    check_lock(lock, PIN_TAG, {name: (PIN_DIR / name).read_bytes() for name in lock.files})


@pytest.mark.req("RTE-01")
def test_the_deployment_loads_its_pin_and_checks_the_hiring_manifest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pin, loaded = _service(PIN_DIR.parent, monkeypatch).load()
    assert pin.version.commit == PIN_COMMIT
    assert "write-outline" in pin.workflow.nodes
    assert loaded.manifest.pin == PIN_TAG


@pytest.mark.req("RTE-01")
def test_a_tampered_pin_file_stops_the_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = _copy(tmp_path)
    workflow = directory / "workflow.yaml"
    workflow.write_text(workflow.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    with pytest.raises(PinRefusedError, match="workflow.yaml is not the vendored file"):
        _service(tmp_path, monkeypatch).load()


@pytest.mark.req("RTE-01")
def test_a_missing_pin_file_or_a_lock_for_another_pin_stops_the_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = _copy(tmp_path)
    (directory / "delivery-contract.yaml").unlink()
    with pytest.raises(PinRefusedError, match="delivery-contract.yaml is missing"):
        _service(tmp_path, monkeypatch).load()
    lock = parse_lock((PIN_DIR / LOCK_FILE).read_text(encoding="utf-8"))
    with pytest.raises(PinRefusedError, match="not the deployment's pin"):
        check_lock(lock, "v3.0.0-rc.8", {})


@pytest.mark.req("RTE-01")
def test_a_hiring_manifest_that_does_not_fit_the_pin_stops_the_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = _copy(tmp_path)
    manifest = directory / "hiring.yaml"
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(
        text.replace("skills: [write-outline, write-prd]", "skills: [write-outline, write-poem]"),
        encoding="utf-8",
    )
    with pytest.raises(PinRefusedError, match="write-poem is not a lane skill"):
        _service(tmp_path, monkeypatch).load()
