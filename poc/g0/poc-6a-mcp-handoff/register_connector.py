"""Register the scratch Mandate MCP server on 3190 through the native connector flow.

1. POST /companies/:id/tools/apps/connect  (pasted URL, bearer key stored as a Paperclip secret)
2. POST /companies/:id/tools/apps/:connectionId/finish  (enable the catalog, access: the PM only)
3. PATCH /tool-connections/:id  (headerPolicy: forward the caller's company, agent, issue, run)
Usage: .venv/bin/python register_connector.py connect | finish <connectionId> <entryId,...>
       | forward-context <connectionId>
       | ask-first <connectionId> <entryId,...> <askFirstEntryId,...>
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from paperclip_api import COMPANY, PM_AGENT, call, client, show

LINK = "http://host.docker.internal:8061/mcp"
TOKEN_FILE = Path(os.path.expanduser("~/.mandate/secrets/poc/handoff-mcp.token"))


def connect() -> None:
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    with client() as c:
        out = call(c, "POST", f"/companies/{COMPANY}/tools/apps/connect", {
            "link": LINK,
            "name": "Mandate",
            "authMode": "bearer",
            "credentialValues": {"credentials.authorization": token},
        })
    show(out)


def finish(connection_id: str, entry_ids: list[str], ask_first: list[str] | None = None) -> None:
    """Enable entries for the PM. Ask-first entries get a native `require_approval` policy."""
    with client() as c:
        out = call(c, "POST", f"/companies/{COMPANY}/tools/apps/{connection_id}/finish", {
            "enabledCatalogEntryIds": entry_ids,
            "askFirstCatalogEntryIds": ask_first or [],
            "preserveExistingAccess": ask_first is not None,
            "access": {"agentIds": [PM_AGENT]},
        })
    show(out)




def forward_context(connection_id: str) -> None:
    """Ask the gateway to forward who called (company, agent, issue, run) as metadata headers."""
    with client() as c:
        conn = call(c, "GET", f"/tool-connections/{connection_id}")
        assert isinstance(conn, dict)
        config = dict(conn["config"])
        config["headerPolicy"] = {"metadata": {"forward": [
            "company_id", "agent_id", "issue_id", "run_id", "correlation_id", "gateway_session_id"]}}
        out = call(c, "PATCH", f"/tool-connections/{connection_id}", {"config": config})
    assert isinstance(out, dict)
    show(out.get("config"))


if __name__ == "__main__":
    if sys.argv[1] == "connect":
        connect()
    elif sys.argv[1] == "ask-first":
        finish(sys.argv[2], sys.argv[3].split(","), sys.argv[4].split(","))
    elif sys.argv[1] == "forward-context":
        forward_context(sys.argv[2])
    else:
        finish(sys.argv[2], sys.argv[3].split(","))
