"""Open PoC 6's step issues on 3190 (G0 scratch, deleted in G2).

Usage: .venv/bin/python open_steps.py pm-asm01 | decider <visit>
"""

from __future__ import annotations

import sys

from paperclip_api import COMPANY, PM_AGENT, call, client, show

DECIDER = "def2f2fd-5f37-5c67-a1de-86e7f32e5bd0"
INIT = "INIT-MANDATE-901"
PR_URL = "https://github.com/drivestream-lab/mandate-sandbox-meta/pull/1873"

PM_BODY = f"""Initiative: **{INIT}**. Step: **write-prd** (a revision for the prd gate).
Pull request: {PR_URL} (head branch `initiative/{INIT}`).

The prd gate refuses the PRD today: `check.py prd {INIT}` prints
`assumption-open-at-gate: ASM-01 due by prd-gate is open`. ASM-01 (the kill assumption: the
build of `mandate-sandbox-svc` can carry its git commit and version at build time) is to be
confirmed by `mandate-sandbox-devs`, the team that builds the service, at the prd gate. In this
org the Tech Lead owns the engineering of `mandate-sandbox-svc`.

1. Ask the Tech Lead to confirm ASM-01, as a child question issue assigned to the Tech Lead that
   blocks this step, as your persona says. The Tech Lead reads `drivestream-lab/mandate-sandbox-svc`
   (branch `develop`) with its GitHub read tools.
2. Fold the answer into the PRD as your `write-prd` skill says for an assumption: ASM-01's status
   in the assumptions table and in the manifest, with a `status_note` that names who confirmed it,
   where (the child issue) and on what evidence. If the answer is that the build cannot carry
   them, follow ASM-01's "default if false" instead and stop.
3. Desk: `/desk/mandate-sandbox/mandate-sandbox-meta`, on branch `initiative/{INIT}` at the pull
   request's head. Edit `docs/prd/{INIT}.md` in place; change nothing else. Never run git.
4. Checks: `python3 prayog-skills/scripts/check.py write-prd {INIT}` and the gate's own
   `python3 prayog-skills/scripts/check.py prd {INIT}` must both print PASS.
5. Hand off with Mandate's `handoff` tool (step `write-prd`, the handoff path check.py prints).
   Mandate's forge then commits your edit to the pull request.
"""


def decider_body(visit: int) -> str:
    again = ("\nThis is a re-review: the pull request's head moved after your approval and GitHub "
             "dismissed it. Read the new head and decide again.\n") if visit > 1 else ""
    return f"""Initiative: **{INIT}**. Gate: **prd** (visit {visit}). Pull request: {PR_URL}.
{again}
Decide whether the PRD merges, as your persona and the `sign-gate` skill say.

- Desk (read only): `/desk/mandate-sandbox/mandate-sandbox-meta`, branch `initiative/{INIT}` at the
  pull request's head. The facts: `python3 prayog-skills/scripts/check.py prd {INIT}` there
  (findings, drop paths, every ACCEPTED RISK). You may also read the pull request with your
  GitHub read tools.
- Give your decision with Mandate's `sign_gate` tool: `initiative` {INIT}, `gate` prd, `verdict`
  approve or refuse, `reasons` numbered, quoting every accepted risk verbatim.
- Post your decision and Mandate's answer on this issue. Never run git; Mandate's gate App signs.
"""


def main(kind: str, args: list[str]) -> None:
    with client() as c:
        if kind == "pm-asm01":
            body = {"title": f"write-prd revise: {INIT}, confirm ASM-01 for the prd gate (PoC 6)",
                    "description": PM_BODY, "status": "todo", "assigneeAgentId": PM_AGENT}
        else:
            visit = int(args[0])
            body = {"title": f"prd gate: {INIT}, PR #1873 (PoC 6, visit {visit})",
                    "description": decider_body(visit), "status": "todo",
                    "assigneeAgentId": DECIDER}
        out = call(c, "POST", f"/companies/{COMPANY}/issues", body)
    assert isinstance(out, dict)
    show({k: out.get(k) for k in ("id", "identifier", "status", "assigneeAgentId", "createdAt")})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
