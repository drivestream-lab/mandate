"""PoC 6a-3: put Paperclip's native task watchdog on a fresh step and leave the step stalled.

1. Create a write-outline step issue, unassigned, status todo (no agent is woken).
2. PUT /issues/:id/watchdog with the Delivery Coordinator as the watchdog agent.
3. Move the step to in_review with no reviewer and no evidence (a false stop).
Then Paperclip's own reconciliation should wake the watchdog. No Mandate code runs.
Usage: watchdog_probe.py <initiative>
"""

from __future__ import annotations

import sys

from paperclip_api import COMPANY, call, client, show

WATCHDOG_AGENT = "4a794736-b8d4-5eaa-b61d-05556f0431e4"  # mandate-sandbox delivery-coordinator
PM = "ea6d118b-e4f2-53a0-90ec-2551c6eadf8a"

INSTRUCTIONS = f"""This is a write-outline step of the PM lane. A stop is legitimate only if
both are true: the file docs/outline/<initiative>.md exists on the desk checkout
/desk/mandate-sandbox/mandate-sandbox-meta, and the thread shows Mandate's handoff answer
`status: accepted`. Otherwise the stop is false: restore a live path by assigning the step to the
product manager (agent {PM}) with status todo, and comment what is missing."""


def main(initiative: str) -> None:
    with client() as c:
        issue = call(c, "POST", f"/companies/{COMPANY}/issues", {
            "title": f"write-outline: {initiative} (PoC 6a-3, task watchdog)",
            "description": f"Initiative: **{initiative}**. Step: **write-outline** for the PM.\n\n"
                           "Staged for PoC 6a-3: this step is moved to in_review with no reviewer "
                           "and no outline, a false stop for the watchdog to catch.",
            "status": "todo",
        })
        assert isinstance(issue, dict)
        wd = call(c, "PUT", f"/issues/{issue['id']}/watchdog",
                  {"agentId": WATCHDOG_AGENT, "instructions": INSTRUCTIONS})
        moved = call(c, "PATCH", f"/issues/{issue['id']}", {"status": "in_review"})
    assert isinstance(moved, dict)
    show({"issue": {k: issue.get(k) for k in ("id", "identifier", "createdAt")},
          "watchdog": wd, "status": moved.get("status"), "updatedAt": moved.get("updatedAt")})


if __name__ == "__main__":
    main(sys.argv[1])
