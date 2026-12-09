"""Print a step issue's tree until it settles (G0 scratch). Usage: watch.py <issueId> <maxSeconds>"""
import sys, time
import paperclip_api as p
issue, limit = sys.argv[1], int(sys.argv[2])
c = p.client(); seen = None; t0 = time.time()
while time.time() - t0 < limit:
    i = c.get(f"/issues/{issue}").json()
    kids = c.get(f"/companies/{p.COMPANY}/issues", params={"parentId": issue}).json()
    kids = kids if isinstance(kids, list) else kids.get("issues", [])
    kids = [k for k in kids if k.get("parentId") == issue]
    state = (i["status"], tuple((k["identifier"], k["status"]) for k in kids))
    if state != seen:
        print(time.strftime("%H:%M:%S"), i["identifier"], state, flush=True); seen = state
    if i["status"] in ("done", "blocked", "cancelled", "in_review"):
        break
    time.sleep(10)
