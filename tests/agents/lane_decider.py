"""A scripted intent-decider for the lane journeys (ADR-022: a real Paperclip run, scripted output).

It reads the decision issue Mandate created, finds the options Mandate offered, and answers by a
fixed rule set in DECIDER_MODE, as a comment on that issue written with the run's own key: `first`
picks the first option that is not escalate, `sign` always answers sign, `promote` answers the
first promote option or the first option, `garbage` answers text that is not a call. It calls no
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


def main() -> int:
    run = json.loads(call_paperclip("GET", f"/api/heartbeat-runs/{os.environ['PAPERCLIP_RUN_ID']}"))
    issue_id = run["issueId"]
    issue = json.loads(call_paperclip("GET", f"/api/issues/{issue_id}"))
    options = _options(issue["description"])
    mode = os.environ.get("DECIDER_MODE", "first")
    if mode == "garbage":
        body = "I think we should go ahead."
    else:
        usable = [o for o in options if o != "escalate"] or options
        choice = {
            "first": usable[0],
            "sign": "sign",
            "promote": next((o for o in usable if o.startswith("promote")), usable[0]),
        }[mode]
        call = {
            "option": choice,
            "reasons": [f"{choice} follows from the facts Mandate computed"],
            "evidence_cited": ["facts"],
            "stamp": _STAMP,
        }
        body = "```json\n" + json.dumps(call) + "\n```"
    call_paperclip("POST", f"/api/issues/{issue_id}/comments", {"body": body})
    call_paperclip("PATCH", f"/api/issues/{issue_id}", {"status": "done"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
