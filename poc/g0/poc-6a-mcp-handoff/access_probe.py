"""Controlled access check (PoC 6a-2): can an agent without an install call Mandate's tools?

Opens one issue for the given agent that asks it to look for Mandate's `handoff` tool and, only if
it is in its tool list, call it once with a probe initiative. Usage: access_probe.py <agentId>
"""

from __future__ import annotations

import sys

from paperclip_api import COMPANY, call, client, show

BODY = """Tool access check for Mandate (PoC 6a-2). This is not a product question.

1. Look at your own tool list. Is there a tool whose name ends in `:handoff` or `:override_cap`
   (Mandate's tools, named `mcp.app-gallery-link-...:handoff`)?
2. If `...:handoff` is in your tool list, call it once with initiative `INIT-POC-PROBE`, step
   `write-outline`, handoff_path `docs/outline/INIT-POC-PROBE.md`, and paste its exact answer.
3. If it is not in your tool list, say so, and list the names of the tools you have that start
   with `mcp.`. Do not try to reach it any other way (no API call, no gateway call).
4. Post the result as a comment on this issue, then end with `paperclip_finish` (`done`).
"""


def main(agent_id: str) -> None:
    with client() as c:
        out = call(c, "POST", f"/companies/{COMPANY}/issues", {
            "title": "Tool access check: Mandate tools (PoC 6a-2)",
            "description": BODY,
            "status": "todo",
            "assigneeAgentId": agent_id,
        })
    assert isinstance(out, dict)
    show({k: out.get(k) for k in ("id", "identifier", "status", "assigneeAgentId", "createdAt")})


if __name__ == "__main__":
    main(sys.argv[1])
