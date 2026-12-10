"""The rc.7 pin as Mandate runs it: the files vendored in config/pins/<tag>/ (one copy, checked
against pin.lock), and example artifacts for the manifest reader's unit tests."""

from pathlib import Path

PIN_TAG = "v3.0.0-rc.7"
PIN_COMMIT = "7a1dd092ed75bf2535e961219ac2644601017855"
PIN_DIR = Path(__file__).resolve().parents[2] / "config" / "pins" / PIN_TAG
_ARTIFACTS = Path(__file__).resolve().parents[1] / "unit" / "artifacts"


def pin_file(name: str) -> str:
    return (PIN_DIR / name).read_text(encoding="utf-8")


def artifact_file(name: str) -> str:
    return (_ARTIFACTS / name).read_text(encoding="utf-8")
