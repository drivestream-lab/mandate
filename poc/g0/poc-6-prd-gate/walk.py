"""Open the next PM-lane step after each accepted handoff and wait for it (G0 scratch).

Usage: walk.py <initiative> <maxSeconds>. Stops when a handoff's next line leaves the
write-prd/run-readiness loop (promote or open-pr), or on a refusal, or a blocked step with no
open children, or the time limit.
"""
import json, sys, time
from pathlib import Path
import paperclip_api as p
import open_steps
PM, REVIEWER = p.PM_AGENT, "86e04aad-6f55-5c55-b847-1488a0221ecd"
init, limit = sys.argv[1], int(sys.argv[2])
log = Path("service-log.jsonl"); c = p.client(); t0 = time.time()
def last_handoff():
    rows = [json.loads(l) for l in log.read_text().splitlines() if '"tool_result", "tool": "handoff"' in l]
    rows = [r for r in rows if r["initiative"] == init]
    return rows[-1] if rows else None
seen = last_handoff()["judged_at"]
while time.time() - t0 < limit:
    time.sleep(10)
    h = last_handoff()
    if h["judged_at"] == seen:
        continue
    seen = h["judged_at"]
    nxt = " ".join(h["next_lines"])
    print(time.strftime("%H:%M:%S"), h["step"], h["status"], h["refusal"], nxt[:160], flush=True)
    if h["status"] != "accepted":
        break
    if "/run-readiness" in nxt:
        step, agent = "run-readiness", REVIEWER
    elif "/write-prd" in nxt:
        step, agent = "write-prd", PM
    else:
        break
    time.sleep(15)  # let the forge commit land first
    with p.client() as cc:
        out = p.call(cc, "POST", f"/companies/{p.COMPANY}/issues", {
            "title": f"{step}: {init} (PoC 6 gate walk)",
            "description": open_steps.step_body(init, step, ""), "status": "todo",
            "assigneeAgentId": agent})
    print(time.strftime("%H:%M:%S"), "opened", out["identifier"], step, flush=True)
