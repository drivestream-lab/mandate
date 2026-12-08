"""A scripted product-manager agent for the lane journeys (ADR-022: a real Paperclip run, scripted
output). It reads the step issue Mandate filed, works in the desk the issue names (the shared
checkout of the meta repo, on the item's branch), and writes the papers of the pinned skills there:
files copied from the pin's own good fixtures (`pm_papers/`, see SOURCE.txt), which the pin's
check.py passes for the node. The skills write their own manifest inside the paper; the agent
writes no other handoff.

It runs write-outline, write-prd (a candidate, or the promote) and run-readiness. Which paper it
writes comes from what is on the desk: the readiness rounds follow the report already there (no
report: a blocking question is open and it asks for input; that round's report: a rival is
named and write-prd drafts candidate 2; then a pass that recommends promoting, and write-prd
promotes, so the pull request opens). It calls no model and holds no GitHub identity.
"""

import json
import os
import re
import sys
from pathlib import Path

from tests.agents.agent_runtime import call_paperclip

_PAPERS = Path(__file__).parent / "pm_papers"


def _paper(name: str, ident: str) -> str:
    return (_PAPERS / name).read_text("utf-8").replace("@ID@", ident)


def _write(desk: Path, path: str, text: str) -> None:
    target = desk / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, "utf-8")


def _candidate(ident: str, n: int) -> str:
    return f"docs/prd/{ident}/{n}.md"


def main() -> int:
    run = json.loads(call_paperclip("GET", f"/api/heartbeat-runs/{os.environ['PAPERCLIP_RUN_ID']}"))
    issue_id = run["issueId"]
    text = json.loads(call_paperclip("GET", f"/api/issues/{issue_id}"))["description"]
    skill = re.match(r"/([a-z-]+) (\S+)\n", text)
    folder = re.search(r"at (/\S+), prepared", text)
    assert skill is not None and folder is not None, "the issue names no skill or no desk"
    name, ident = skill.group(1), skill.group(2)
    desk = Path(folder.group(1))
    report = f"docs/readiness/{ident}/report.md"
    questions = f"docs/readiness/{ident}/questions.md"
    seen = (desk / report).read_text("utf-8") if (desk / report).is_file() else ""
    if name == "write-outline":
        _write(desk, f"docs/outline/{ident}.md", _paper("outline.md", ident))
    elif name == "write-prd":
        if '"action": "promote"' in seen:
            _write(desk, f"docs/prd/{ident}.md", _paper("prd.md", ident))
        else:
            n = 2 if (desk / _candidate(ident, 1)).is_file() else 1
            _write(desk, _candidate(ident, n), _paper(f"candidate-{n}.md", ident))
    elif name == "run-readiness":
        if os.environ.get("READINESS") == "stuck":
            # The pin's own paper for a loop at its cap with no escalation: check.py FAILs it
            # (`unescalated-exhaustion`) every time, whatever the findings say.
            round_ = "stuck"
        elif not seen:
            round_ = "1"
        else:
            round_ = "2" if '"outcome": "needs-input"' in seen else "3"
        _write(desk, report, _paper(f"readiness-{round_}-report.md", ident))
        _write(desk, questions, _paper(f"readiness-{round_}-questions.md", ident))
    else:
        print(f"unknown skill {name}", file=sys.stderr)
        return 2
    call_paperclip("PATCH", f"/api/issues/{issue_id}", {"status": "done"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
