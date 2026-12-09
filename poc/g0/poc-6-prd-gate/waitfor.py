"""Wait until an issue tree leaves a state (G0 scratch). Usage: waitfor.py <issueId> <maxSeconds> <stopWhenStatus,...>"""
import sys, time
import paperclip_api as p
issue, limit, stops = sys.argv[1], int(sys.argv[2]), sys.argv[3].split(",")
c = p.client(); seen = None; t0 = time.time()
while time.time() - t0 < limit:
    i = c.get(f"/issues/{issue}").json()
    kids = c.get(f"/companies/{p.COMPANY}/issues", params={"parentId": issue}).json()
    kids = [k for k in (kids if isinstance(kids, list) else kids.get("issues", [])) if k.get("parentId") == issue]
    state = (i["status"], tuple((k["identifier"], k["status"]) for k in kids))
    if state != seen:
        print(time.strftime("%H:%M:%S"), i["identifier"], state, flush=True); seen = state
    if i["status"] in stops:
        break
    time.sleep(10)
