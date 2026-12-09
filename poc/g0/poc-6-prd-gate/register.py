"""PoC 6 Paperclip set-up on 3190 through native routes (G0 scratch, deleted in G2).

Usage: .venv/bin/python register.py <command> [args]
  github-connect                       connect "Mandate GitHub (read-only)" (Mandate's /github/mcp)
  catalog <connectionId>               list a connection's catalog (name, risk, read-only, id)
  github-finish <connectionId>         enable the read catalog; install for Tech Lead, PM, decider
  forward-context <connectionId>       forward the caller's company, agent, issue, run headers
  block-writes <connectionId>          gateway policy: block every write or destructive tool
  refresh <connectionId>               refresh a connection's catalog (new Mandate tools)
  review-new <profileId> <entry> <allow|keep_blocked>   decide a quarantined new tool
  decider-profile <connectionId> <signGateEntryId>      sign_gate only, bound to the decider
  installs <connectionId> <agentId,...>                 set the connection's agent installs
  effective <agentId>                  the agent's effective tool profile (what a run gets)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from paperclip_api import COMPANY, PM_AGENT, call, client, show

TECH_LEAD = "19c47662-d5d9-5189-98f4-111c83cfb388"
DECIDER = "def2f2fd-5f37-5c67-a1de-86e7f32e5bd0"  # Head of Product, intent-decider
GITHUB_LINK = "http://host.docker.internal:8061/github/mcp"
TOKEN_FILE = Path(os.path.expanduser("~/.mandate/secrets/poc/handoff-mcp.token"))


def main(cmd: str, args: list[str]) -> None:
    with client() as c:
        if cmd == "github-connect":
            token = TOKEN_FILE.read_text(encoding="utf-8").strip()
            show(call(c, "POST", f"/companies/{COMPANY}/tools/apps/connect", {
                "link": GITHUB_LINK, "name": "Mandate GitHub (read-only)", "authMode": "bearer",
                "credentialValues": {"credentials.authorization": token}}))
        elif cmd == "catalog":
            out = call(c, "GET", f"/tool-connections/{args[0]}/catalog")
            assert isinstance(out, dict)
            for e in out["catalog"]:
                print(e["id"], e["toolName"], e.get("riskLevel"), "ro" if e.get("isReadOnly") else "",
                      "W" if e.get("isWrite") else "", "D" if e.get("isDestructive") else "",
                      e.get("status"), e.get("quarantineState") or e.get("reviewState") or "")
        elif cmd == "github-finish":
            out = call(c, "GET", f"/tool-connections/{args[0]}/catalog")
            assert isinstance(out, dict)
            ids = [e["id"] for e in out["catalog"]]
            show(call(c, "POST", f"/companies/{COMPANY}/tools/apps/{args[0]}/finish", {
                "enabledCatalogEntryIds": ids, "askFirstCatalogEntryIds": [],
                "preserveExistingAccess": False,
                "access": {"agentIds": [TECH_LEAD, PM_AGENT, DECIDER]}}))
        elif cmd == "forward-context":
            conn = call(c, "GET", f"/tool-connections/{args[0]}")
            assert isinstance(conn, dict)
            config = dict(conn["config"])
            config["headerPolicy"] = {"metadata": {"forward": [
                "company_id", "agent_id", "issue_id", "run_id", "correlation_id",
                "gateway_session_id"]}}
            out = call(c, "PATCH", f"/tool-connections/{args[0]}", {"config": config})
            assert isinstance(out, dict)
            show(out.get("config"))
        elif cmd == "block-writes":
            show(call(c, "POST", f"/companies/{COMPANY}/tools/policies", {
                "name": "mandate-github-read-only",
                "description": "Mandate GitHub (read-only): block every write or destructive "
                               "tool for every agent, whatever the App may do (PoC 6).",
                "policyType": "block", "priority": 0, "enabled": True,
                "selectors": {"connectionId": args[0]},
                "conditions": {"risk": {"isWrite": True}}}))
        elif cmd == "refresh":
            show(call(c, "POST", f"/tool-connections/{args[0]}/catalog/refresh"))
        elif cmd == "review-new":
            show(call(c, "POST", f"/tool-profiles/{args[0]}/new-tools/review", {
                "decisions": [{"catalogEntryId": args[1], "decision": args[2]}]}))
        elif cmd == "decider-profile":
            prof = call(c, "POST", f"/companies/{COMPANY}/tools/profiles", {
                "profileKey": "mandate-intent-decider", "name": "Mandate: intent-decider",
                "description": "sign_gate for the prd gate's decider only (PoC 6).",
                "defaultAction": "deny",
                "entries": [{"selectorType": "catalog_entry", "effect": "include",
                             "connectionId": args[0], "catalogEntryId": args[1]}]})
            assert isinstance(prof, dict)
            show(prof)
            show(call(c, "POST", f"/companies/{COMPANY}/tools/profiles/{prof['id']}/bind", {
                "targetType": "agent", "targetId": DECIDER}))
        elif cmd == "installs":
            show(call(c, "PUT", f"/tool-connections/{args[0]}/installs", {
                "installs": [{"targetType": "agent", "targetId": a} for a in args[1].split(",")]}))
        elif cmd == "effective":
            out = call(c, "GET", f"/companies/{COMPANY}/tools/profiles/effective/agents/{args[0]}")
            assert isinstance(out, dict)
            print("profiles:", [(p["name"], p["id"]) for p in out["profiles"]])
            print("tools:", sorted(t.get("toolName", "?") for t in out.get("allowedTools", [])))
            print("installed:", [x.get("name") for x in out.get("installedConnections", [])])
        else:
            sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
