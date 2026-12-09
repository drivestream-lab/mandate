"""Idempotency keys (ER-01, LED-03): one key per act, from programme, initiative, step, attempt."""

import re

_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class IdempotencyKeyError(ValueError):
    """A part of the key is empty or holds a character that could make two acts share a key."""


def idempotency_key(
    programme: str, initiative: str | None, step: str | None, attempt: int, act: str
) -> str:
    """The key of one act. Absent parts are written as `-`, so no two acts' keys collide."""
    if attempt < 1:
        raise IdempotencyKeyError(f"attempt {attempt} is not 1 or more")
    parts = [programme, initiative or "-", step or "-", str(attempt), act]
    for part in (programme, act, *(p for p in (initiative, step) if p is not None)):
        if not _PART.fullmatch(part):
            raise IdempotencyKeyError(f"{part!r} is not a plain key part")
    return "/".join(parts)
