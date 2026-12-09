"""The rc.7 pin content the pin reader's unit tests read (copied from prayog-skills 7a1dd09)."""

from pathlib import Path

PIN_TAG = "v3.0.0-rc.7"
PIN_COMMIT = "7a1dd092ed75bf2535e961219ac2644601017855"
_CONTENT = Path(__file__).resolve().parent.parent / "unit" / "pin_content" / PIN_TAG


def pin_file(name: str) -> str:
    return (_CONTENT / name).read_text(encoding="utf-8")
