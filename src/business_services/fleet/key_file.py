"""The coordinator's key file: read it as missing when it is empty or unreadable, and write it
without a moment in which anyone else could read it."""

import os
import stat
from pathlib import Path
from uuid import uuid4


def key_file_usable(path: Path) -> bool:
    """A key file that is there, readable, not empty and private to its owner (mode 0600 or
    tighter). Anything else counts as missing, so a key that others could read is never used and a
    new one is minted."""
    try:
        if stat.S_IMODE(os.stat(path).st_mode) & 0o077:
            return False
        return bool(path.read_text(encoding="utf-8").strip())
    except (OSError, UnicodeDecodeError):
        return False


def store_key(path: Path, token: str) -> None:
    """Write the key to a temporary file created with mode 0600, then rename it into place, so a
    crash never leaves a half-written key at the path and the key is never readable by others."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(token)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
