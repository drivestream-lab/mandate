"""A scripted intent-decider for the lane journeys (ADR-022: a real Paperclip run, scripted output).

It reads the decision issue Mandate created, finds the options Mandate offered, and answers by a
fixed rule set in DECIDER_MODE, as a comment on that issue written with the run's own key: `first`
picks the first option that is not escalate, `sign` always answers sign, `promote` answers the
first promote option or the first option, `garbage` answers a block that is not a call, `escalate_first_visit` walks like `lane` but escalates the sign gate on its first visit (the pull request stays open and unsigned for a journey); a later visit signs, `sign_ok` signs with the stamp the decision issue allows (read from the issue, never a fixed copy). Every
mode first posts a plain progress note, which is not an answer. It calls no
model and holds no GitHub identity.
"""

import json
import os
import re
import sys

from tests.agents.agent_runtime import call_paperclip

_STAMP = {
    "role": "intent-decider",
    "skill": "sign-gate",
    "skill_version": "1",
    "profile": "meta-pm",
    "kind": "initiative",
    "model": "scripted",
}


def _options(description: str) -> list[str]:
    found = re.search(r"must be one of (\[.*?\])\.", description)
    return list(json.loads(found.group(1))) if found else []


def _lane_choice(usable: list[str]) -> str:
    """A PM's cycle: follow the pass edge, sign, or authorise when offered; answer questions; name
    the rival; promote the latest n; the first option only as a last resort."""
    for wanted in ("sign", "proceed", "pass", "answer", "rival-shape"):
        if wanted in usable:
            return wanted
    promotes = sorted(o for o in usable if o.startswith("promote"))
    return promotes[-1] if promotes else usable[0]


def main() -> int:
    run = json.loads(call_paperclip("GET", f"/api/heartbeat-runs/{os.environ['PAPERCLIP_RUN_ID']}"))
    issue_id = run["issueId"]
    issue = json.loads(call_paperclip("GET", f"/api/issues/{issue_id}"))
    options = _options(issue["description"])
    mode = os.environ.get("DECIDER_MODE", "first")
    hint = re.search(r"```json mandate-stamp\n(.*?)```", issue["description"], re.DOTALL)
    stamp = _STAMP
    if hint is not None:
        allowed = json.loads(hint.group(1))
        stamp = {
            "role": allowed["role"],
            "skill": allowed["skill"],
            "skill_version": allowed["skill_version"],
            "profile": allowed["profile"],
            "kind": allowed["kind"],
            "model": allowed["model"],
        }
    if mode == "sign_ok" and hint is None:
        print(
            "sign_ok needs the stamp the decision issue allows; the issue names none",
            file=sys.stderr,
        )
        return 2
    call_paperclip("POST", f"/api/issues/{issue_id}/comments", {"body": "Looking at the facts."})
    if mode == "garbage":
        body = '```json\n{"option": ""}\n```'
    else:
        usable = [o for o in options if o != "escalate"] or options
        first_visit = "(visit 1," in str(issue.get("title", ""))
        if mode == "escalate_first_visit" and "sign" in usable and first_visit:
            usable = ["escalate"]  # the first run of the gate is left to the journey
        choice = {
            "first": usable[0],
            "sign": "sign",
            "sign_ok": "sign",
            "promote": next((o for o in usable if o.startswith("promote")), usable[0]),
            "lane": _lane_choice(usable),
            "escalate_first_visit": usable[0] if usable == ["escalate"] else _lane_choice(usable),
        }[mode]
        call = {
            "option": choice,
            "reasons": [f"{choice} follows from the facts Mandate computed"],
            "evidence_cited": ["facts"],
            "stamp": _STAMP if mode == "sign" else stamp,
        }
        body = "```json\n" + json.dumps(call) + "\n```"
    call_paperclip("POST", f"/api/issues/{issue_id}/comments", {"body": body})
    call_paperclip("PATCH", f"/api/issues/{issue_id}", {"status": "done"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
