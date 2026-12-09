"""Open PoC 6's step issues on 3190 (G0 scratch, deleted in G2).

Usage: .venv/bin/python open_steps.py pm-asm01 | decider <visit> <initiative> <prNumber>
       .venv/bin/python open_steps.py outline|authorise <initiative>
       .venv/bin/python open_steps.py step <initiative> <step> <agentId> [note]
"""

from __future__ import annotations

import sys

from paperclip_api import COMPANY, PM_AGENT, SPM_AGENT, call, client, show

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


BRIEF_902 = """Testers who use `mandate-sandbox-svc` in sandbox walk-throughs often call a route that does
not exist (a typo, or an old path). Today an unknown route answers 404 with FastAPI's default
body `{"detail": "Not Found"}`, which does not say which method and path were asked for, so a
tester cannot tell a typo from a missing feature without reading the code. We want the 404 for an
unknown route to name the method and the path that were requested. Constraints: read-only, no new
storage, no change to authentication, `GET /health` unchanged. Out of scope: other error
statuses, logging, metrics."""

STEP_SKILL = {"write-outline": "write-outline", "write-prd": "write-prd",
              "run-readiness": "run-readiness"}


def step_body(initiative: str, step: str, note: str) -> str:
    brief = f"\n## Brief\n\n{BRIEF_902}\n" if step == "write-outline" else ""
    return f"""Initiative: **{initiative}**. Step: **{step}**.

Run your `{STEP_SKILL.get(step, step)}` skill for this step.

- Desk: `/desk/mandate-sandbox/{initiative}`, branch `initiative/{initiative}` is checked
  out for you. The pin is `prayog-skills/` in that checkout (v3.0.0-rc.7). Write your files there,
  in place. Never run git.
- Gate: `python3 prayog-skills/scripts/check.py {step} {initiative}` from the desk root.
- Hand off with Mandate's `handoff` tool when check.py passes, as your persona says. Mandate's
  forge then commits your files to the initiative's branch.
{note}{brief}"""


def decider_body(visit: int, initiative: str, pr: int) -> str:
    url = f"https://github.com/drivestream-lab/mandate-sandbox-meta/pull/{pr}"
    desk = ("/desk/mandate-sandbox/mandate-sandbox-meta" if initiative == INIT
            else f"/desk/mandate-sandbox/{initiative}")
    again = ("\nThis is a re-review: the pull request's head moved after your approval and GitHub "
             "dismissed it. Read the new head and decide again.\n") if visit > 1 else ""
    return f"""Initiative: **{initiative}**. Gate: **prd** (visit {visit}). Pull request: {url}.
{again}
Decide whether the PRD merges, as your persona and the `sign-gate` skill say.

- Desk (read only): `{desk}`, branch `initiative/{initiative}` at the pull request's head. The
  facts: `python3 prayog-skills/scripts/check.py prd {initiative}` there (findings, drop paths,
  every ACCEPTED RISK). You may also read the pull request with your GitHub read tools.
- Give your decision with Mandate's `sign_gate` tool: `initiative` {initiative}, `gate` prd,
  `verdict` approve or refuse, `reasons` numbered, quoting every accepted risk verbatim.
- Post your decision and Mandate's answer on this issue. Never run git; Mandate's gate App signs.
"""


def outline_body(initiative: str) -> str:
    return f"""Initiative: **{initiative}**. The outline decision (advisory; Mandate's own decision).

`write-outline` passed and Mandate committed `docs/outline/{initiative}.md` on
`initiative/{initiative}` (desk `/desk/mandate-sandbox/{initiative}`, read only). Reply here as
your persona says: approve, approve with comments, or skip, with your reasons. A refusal is advice
for the PM, never a stop.
"""


def spm_authorise_body(initiative: str) -> str:
    return f"""Initiative: **{initiative}**. Step: **prd-pr-action** (`authorization: explicit`).

The PRD was promoted and Mandate committed it on `initiative/{initiative}` (desk
`/desk/mandate-sandbox/{initiative}`, read only). Opening the PRD pull request into `develop`
needs your explicit authorisation, as your persona says. Reply **authorise** or **hold**, with
your reason. On authorise, Mandate's forge App opens the pull request; you never touch GitHub.
"""


def main(kind: str, args: list[str]) -> None:
    with client() as c:
        if kind == "step":
            initiative, step, agent = args[0], args[1], args[2]
            note = args[3] if len(args) > 3 else ""
            body = {"title": f"{step}: {initiative} (PoC 6 gate walk)",
                    "description": step_body(initiative, step, note), "status": "todo",
                    "assigneeAgentId": agent}
        elif kind == "pm-asm01":
            body = {"title": f"write-prd revise: {INIT}, confirm ASM-01 for the prd gate (PoC 6)",
                    "description": PM_BODY, "status": "todo", "assigneeAgentId": PM_AGENT}
        elif kind == "outline":
            body = {"title": f"outline decision: {args[0]} (PoC 6 gate walk)",
                    "description": outline_body(args[0]), "status": "todo",
                    "assigneeAgentId": DECIDER}
        elif kind == "authorise":
            body = {"title": f"prd-pr-action: authorise the PRD pull request for {args[0]} (PoC 6)",
                    "description": spm_authorise_body(args[0]), "status": "todo",
                    "assigneeAgentId": SPM_AGENT}
        else:
            visit, initiative, pr = int(args[0]), args[1], int(args[2])
            body = {"title": f"prd gate: {initiative}, PR #{pr} (PoC 6, visit {visit})",
                    "description": decider_body(visit, initiative, pr), "status": "todo",
                    "assigneeAgentId": DECIDER}
        out = call(c, "POST", f"/companies/{COMPANY}/issues", body)
    assert isinstance(out, dict)
    show({k: out.get(k) for k in ("id", "identifier", "status", "assigneeAgentId", "createdAt")})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
