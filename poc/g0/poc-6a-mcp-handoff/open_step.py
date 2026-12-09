"""Open one write-outline step issue for the PM on 3190 (the desk is prepared first, see README).

Usage: .venv/bin/python open_step.py <initiative>
"""

from __future__ import annotations

import sys

from paperclip_api import COMPANY, PM_AGENT, call, client, show

BRIEF = """Platform engineers on call cannot tell which build of mandate-sandbox-svc is running.
Today the service exposes only `GET /health`, which returns `ok`; to learn the version or commit
they log into the host. We want them to see the service name, its version and the git commit it
was built from, using build metadata baked in at build time. Constraints: read-only, no change to
authentication, no new storage. Out of scope: metrics, dashboards, uptime history."""


def body(initiative: str) -> str:
    return f"""Initiative: **{initiative}**. Step: **write-outline**.

Run your `write-outline` skill on the brief below.

- Desk: `/desk/mandate-sandbox/mandate-sandbox-meta`, branch `initiative/{initiative}` is checked
  out for you. The pin is `prayog-skills/` in that checkout (v3.0.0-rc.7). Write
  `docs/outline/{initiative}.md` there, in place. Never run git.
- Gate: `python3 prayog-skills/scripts/check.py write-outline {initiative}` from the desk root.
- Hand off with Mandate's `handoff` tool when check.py passes, as your persona says.

## Brief

{BRIEF}
"""


def main(initiative: str) -> None:
    with client() as c:
        out = call(c, "POST", f"/companies/{COMPANY}/issues", {
            "title": f"write-outline: {initiative} (PoC 6a, Mandate handoff over MCP)",
            "description": body(initiative),
            "status": "todo",
            "assigneeAgentId": PM_AGENT,
        })
    assert isinstance(out, dict)
    show({k: out.get(k) for k in ("id", "identifier", "status", "assigneeAgentId", "createdAt")})


if __name__ == "__main__":
    main(sys.argv[1])
