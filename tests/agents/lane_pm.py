"""A scripted product-manager agent for the lane journeys (ADR-022: a real Paperclip run, scripted
output). It reads the step issue Mandate filed, does the skill's job in the way the pinned skills
describe it, and leaves the files and its handoff as issue documents under the keys Mandate named.

It runs write-outline, write-prd (draft or promote) and run-readiness, routed as the pinned
workflow says (rc.6). The readiness rounds follow the item's files Mandate attached to the step
(the lines `- `<path>` is the issue document `<key>``): no questions yet raises a blocking one
and asks for input; questions answered and a lone candidate, a rival is named (findings, so
write-prd drafts n=2); two candidates, readiness passes and recommends promoting n=2, and
write-prd promotes (outcome promoted, so the pull request opens). It calls no model and holds no
GitHub identity.
"""

import json
import os
import re
import sys

from tests.agents.agent_runtime import call_paperclip

_CONTRACT = "sdd-delivery/v3"
_QUESTION = """```yaml
question: Should the first release cover refunds?
scenario: a customer asks for a refund after the window
example: a refund after 31 days
recommendation: A, keep the first release small
options:
  - id: A
    text: leave refunds out
    pros: smaller first release
    cons: some customers write in
  - id: B
    text: include refunds
    pros: fewer support requests
    cons: a larger first release
raiser: product-manager
blocks: true
answer: "{answer}"
round: {round}
```
"""


def _key(path: str) -> str:
    key = path.lower().replace("/", "--").replace(".", "_")
    return key


def _put(issue_id: str, key: str, body: str) -> None:
    call_paperclip(
        "PUT",
        f"/api/issues/{issue_id}/documents/{key}",
        {"format": "markdown", "body": body},
    )


def _document(issue_id: str, key: str) -> str:
    found = json.loads(call_paperclip("GET", f"/api/issues/{issue_id}/documents/{key}"))
    return str(found.get("body") or "")


def _handoff(
    stage: str, outcome: str, next_nodes: list[str], path: str | None, forge: dict[str, object]
) -> str:
    envelope = {
        "handoff": {
            "contract": _CONTRACT,
            "stage": stage,
            "outcome": outcome,
            "artifact": {"path": path},
            "blockers": [],
            "signals": {},
            "next_candidates": next_nodes,
            "human_checkpoint": False,
            "external_action": False,
            "forge": forge,
        }
    }
    return "```yaml\n" + json.dumps(envelope) + "\n```\n"


def main() -> int:
    run = json.loads(call_paperclip("GET", f"/api/heartbeat-runs/{os.environ['PAPERCLIP_RUN_ID']}"))
    issue_id = run["issueId"]
    text = json.loads(call_paperclip("GET", f"/api/issues/{issue_id}"))["description"]
    skill = re.match(r"/([a-z-]+) (\S+)\n", text)
    assert skill is not None
    name, ident = skill.group(1), skill.group(2)
    attached = dict(re.findall(r"^- `([^`]+)` is the issue document `([^`]+)`", text, re.M))
    present = list(attached)
    candidates = [p for p in present if re.fullmatch(rf"docs/prd/{re.escape(ident)}/\d+\.md", p)]
    report = f"docs/readiness/{ident}/report.md"
    if name == "write-outline":
        path = f"docs/outline/{ident}.md"
        _put(issue_id, _key(path), f"# Outline {ident}\n\nA scripted outline.\n")
        _put(issue_id, "handoff", _handoff(name, "pass", ["outline"], path, {"includable": [path]}))
    elif name == "write-prd":
        verdict = _document(issue_id, attached[report]) if report in attached else ""
        promote = re.search(r"promote n=(\d+)", verdict)
        if promote:
            n = promote.group(1)
            path = f"docs/prd/{ident}.md"
            forge: dict[str, object] = {
                "action": "open_draft_pr",
                "draft": False,
                "apply_labels": ["prd/revised"],
                "title": f"prd: {ident}",
                "body-from": path,
                "includable": [path],
            }
            outcome, nxt = "promoted", "prd-pr-action"
        else:
            n = str(len(candidates) + 1)
            path = f"docs/prd/{ident}/{n}.md"
            forge = {"includable": [path]}
            outcome, nxt = "pass", "run-readiness"
        kind = "promote" if promote else "draft"
        _put(issue_id, _key(path), f"# PRD {ident} ({kind} n={n})\n\nA scripted PRD.\n")
        _put(issue_id, "handoff", _handoff(name, outcome, [nxt], path, forge))
    elif name == "run-readiness":
        questions = f"docs/readiness/{ident}/questions.md"
        has_questions = questions in present
        if os.environ.get("READINESS") == "stuck" or not has_questions:
            outcome, answer, round_ = "needs-input", "", 1
        elif len(candidates) < 2:
            outcome, answer, round_ = "findings", "A", 2
        else:
            outcome, answer, round_ = "pass", "A", 3
        _put(issue_id, _key(questions), _QUESTION.format(answer=answer, round=round_))
        rival = " red-team: rival shape named" if len(candidates) == 1 else ""
        promote = f" recommend: promote n={len(candidates)}" if outcome == "pass" else ""
        _put(
            issue_id,
            _key(report),
            f"# Readiness {ident}\n\nverdict {outcome}.{rival}{promote}\n",
        )
        nxt = {"pass": "write-prd", "findings": "write-prd", "needs-input": "run-readiness"}[
            outcome
        ]
        _put(
            issue_id,
            "handoff",
            _handoff(name, outcome, [nxt], report, {"includable": [questions, report]}),
        )
    else:
        print(f"unknown skill {name}", file=sys.stderr)
        return 2
    call_paperclip("PATCH", f"/api/issues/{issue_id}", {"status": "done"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
