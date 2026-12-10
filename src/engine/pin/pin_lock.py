"""The vendored pin files against their lock (RTE-01, ER-09). Pure: the caller reads the bytes.

A file whose sha256 is not the lock's, a file the lock names that is missing, or a lock for
another tag is refused, never repaired.
"""

import hashlib
from collections.abc import Iterator, Mapping

import yaml
from pydantic import ValidationError

from src.engine.pin.pin_reader import WORKFLOW_FILE, PinRefusedError, known_pin
from src.models.pin_models import PinLock

LOCK_FILE = "pin.lock"
CONTRACT_FILE = "delivery-contract.yaml"
PIN_FILES: tuple[str, ...] = (WORKFLOW_FILE, CONTRACT_FILE)
"""The pin files Mandate vendors and reads at start."""


def file_digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def parse_lock(text: str) -> PinLock:
    try:
        return PinLock.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise PinRefusedError(f"{LOCK_FILE} does not load: {error}") from error


def lock_refusals(lock: PinLock, tag: str, contents: Mapping[str, bytes | None]) -> Iterator[str]:
    """Every reason the vendored files are not the locked pin the deployment names."""
    if lock.tag != tag:
        yield f"{LOCK_FILE} is for {lock.tag}, not the deployment's pin {tag}"
    for name in PIN_FILES:
        if name not in lock.files:
            yield f"{LOCK_FILE} names no digest for {name}"
    for name, digest in sorted(lock.files.items()):
        content = contents.get(name)
        if content is None:
            yield f"{name} is missing"
        elif file_digest(content) != digest:
            yield f"{name} is not the vendored file: its sha256 is not the lock's"


def check_lock(lock: PinLock, tag: str, contents: Mapping[str, bytes | None]) -> None:
    """Refuse the vendored pin unless every file matches its lock and the pin is known."""
    causes = tuple(lock_refusals(lock, tag, contents))
    if causes:
        raise PinRefusedError("; ".join(causes))
    known_pin(lock.tag, lock.commit)
