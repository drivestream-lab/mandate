"""Open the PoC 6a-2 step issue: a capped loop where the PM asks Mandate for a cap override.

The scenario is staged (no real readiness rounds ran for this id); what it proves is the native
gateway approval around Mandate's `override_cap` tool. Usage: open_override_step.py <initiative>
"""

from __future__ import annotations

import sys

from paperclip_api import COMPANY, PM_AGENT, call, client, show


def body(initiative: str) -> str:
    return f"""Initiative: **{initiative}**. Step: **write-prd** (revise). PoC 6a-2, staged scenario.

The readiness loop for this PRD has reached its round cap: 5 of 5 rounds, and the last round left
one open finding, a missing kill threshold for the build-info route, which one more revise round
would fix. Another round needs a cap override.

- If you judge one more round is right, ask Mandate for it with your `override_cap` tool
  (`initiative` {initiative}, `step` write-prd, and your reason), as your persona says.
- Do not write or change any file for this step, and do not run the readiness loop.
- When you have Mandate's answer, post it here and finish.
"""


def main(initiative: str) -> None:
    with client() as c:
        out = call(c, "POST", f"/companies/{COMPANY}/issues", {
            "title": f"write-prd revise: {initiative} at its round cap (PoC 6a-2, cap override)",
            "description": body(initiative),
            "status": "todo",
            "assigneeAgentId": PM_AGENT,
        })
    assert isinstance(out, dict)
    show({k: out.get(k) for k in ("id", "identifier", "status", "assigneeAgentId", "createdAt")})


if __name__ == "__main__":
    main(sys.argv[1])
