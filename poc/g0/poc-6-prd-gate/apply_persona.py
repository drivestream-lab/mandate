"""Apply a declared persona override (D5) through Paperclip's instructions API, as a revision.

Usage: .venv/bin/python apply_persona.py <agentId> <file.md>
Reads the current AGENTS.md, sends the new content with baseHash (optimistic concurrency), and
prints the old and new sha256. Restore with the same script and the backup file.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

from paperclip_api import call, client


def main(agent_id: str, new_file: str) -> None:
    content = Path(new_file).read_text(encoding="utf-8")
    with client() as c:
        current = call(c, "GET", f"/agents/{agent_id}/instructions-bundle/file?path=AGENTS.md")
        assert isinstance(current, dict)
        old = str(current["content"])
        base = hashlib.sha256(old.encode()).hexdigest()
        out = call(c, "PUT", f"/agents/{agent_id}/instructions-bundle/file",
                   {"path": "AGENTS.md", "content": content, "baseHash": base})
        assert isinstance(out, dict)
    print("old", base)
    print("new", hashlib.sha256(content.encode()).hexdigest())
    print("revision", {k: out.get(k) for k in ("revisionId", "hash", "updatedAt", "path")})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
