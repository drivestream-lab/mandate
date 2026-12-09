"""Secrets as files: settings hold a path, and the value is read from it at start (ADR-005).

A missing, unreadable or empty file stops the start and names the path; there is no fallback.
"""

from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, SecretStr


class MissingSecretFileError(ValueError):
    """A secret file a setting names is missing, unreadable or empty."""


def read_secret_file(path: Path) -> SecretStr:
    """The secret in the file at path, stripped of surrounding whitespace."""
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise MissingSecretFileError(f"secret file {path} is missing or unreadable") from error
    if not value:
        raise MissingSecretFileError(f"secret file {path} is empty")
    return SecretStr(value)


def _readable_secret_file(path: Path) -> Path:
    read_secret_file(path)
    return path


SecretFilePath = Annotated[Path, AfterValidator(_readable_secret_file)]
"""A settings field holding the path of a secret file that must exist and be non-empty."""
