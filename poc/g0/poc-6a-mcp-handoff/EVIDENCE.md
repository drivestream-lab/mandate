# PoC 6a-1 evidence: the handoff as an MCP tool and a Temporal Update

Live run on Paperclip 3190 (company `b89d96e4-3003-41cc-b62a-82169d2bb9e5`), 9 Dec 2026, UTC.
Result: **pass.** The PM agent (Haiku 5.5) ran write-outline, asked 4 questions as child issues
that the Senior PM answered, wrote the outline on the desk, called Mandate's `handoff` tool
through Paperclip's connector gateway, got `accepted` from a Temporal Update that ran check.py,
posted the answer on its issue and finished `done`. No plugin, no event stream, no nudge, no
person in the loop.

## Where to look

| What | Where |
| --- | --- |
| Step issue | MAN-395 (`b6a39ce7-dc58-4e89-b2a7-70401f30fef3`), http://127.0.0.1:3190/MAN/issues/MAN-395 |
| Question issues | MAN-396 (shape), MAN-397 (exposure), MAN-398 (success), MAN-399 (kill), all answered `Answer: A` by the Senior PM |
| Workflow | `initiative-INIT-POC-061`, run `01a259a2-523a-7a0b-b3f6-16391d00b304`, namespace `mandate-poc`: http://127.0.0.1:8233/namespaces/mandate-poc/workflows/initiative-INIT-POC-061 |
| Connector | application `d4ded971-595b-4516-8865-fc993fdba88d`, connection `06a367f5-0cc4-4ce7-96d8-5b53d50e93c5` ("Mandate"), catalog entry `2d56dfe6-45db-4d48-9cce-7a3d35e9f796` |
| Agent's tool name | `mcp.app-gallery-link-d2be6979-dc4c-417a-ab7c-0585c588c675-06a367f5:handoff` |
| Gateway invocation | `tool_invocations` row `c7640b99-c279-405e-9a35-d4bde7833cd4`: agent PM, issue MAN-395, run `58f6fa2c-329d-4d16-9a09-4a8bd243e6e2`, policy `allow`, status `succeeded` |
| Desk | `/desk/mandate-sandbox/mandate-sandbox-meta`, local branch `initiative/INIT-POC-061` (never pushed), untracked `docs/outline/INIT-POC-061.md` (260 lines) |

## Timeline (UTC)

| Time | Event |
| --- | --- |
| 07:01:02 | `tools/apps/connect` with the pasted URL `http://host.docker.internal:8061/mcp`, bearer key stored as a Paperclip secret. The gateway probed the private address, `healthStatus: ok`, catalog refreshed with `handoff` |
| 07:01:15 | `finish`: tool enabled, access `{agentIds: [PM]}`. One install, target the PM agent only |
| 07:02:13 | PM and Senior PM persona overrides applied through `PUT /agents/:id/instructions-bundle/file` (board key, baseHash) |
| 07:02:59 | Gateway test call (board, `test-calls`) for `INIT-POC-060`: **refused** `check-failed`, finding `missing-artifact`; check.py 314 ms, round trip 441 ms. That smoke workflow was closed |
| 07:03:03 | MAN-395 opened, assigned to the PM; run `2c7a7606` (assignment) |
| 07:04:45 | PM posts its plan: 4 questions to the Senior PM, one per turn |
| 07:04:56 to 07:08:01 | Q1 to Q4 as child issues MAN-396..399 blocking the step; each answered by the Senior PM and `done`; the PM woken natively (`issue_children_completed`) each time; runs `132b4c32`, `6f7bec93`, `06d8668d`, `58f6fa2c` |
| 07:08:59.804 | Gateway invocation starts: `handoff(INIT-POC-061, write-outline, docs/outline/INIT-POC-061.md)` |
| 07:08:59.838 | Update-with-start on `initiative-INIT-POC-061`; activity runs `check.py write-outline INIT-POC-061 --json` on the desk: PASS in 556 ms |
| 07:09:00.439 | Gateway invocation completes (630 ms total; the service measured 596 ms). Result `accepted`, with the `Next:` line |
| 07:09:04 | PM comments on MAN-395: "Mandate handoff: status accepted, workflow_id initiative-INIT-POC-061, no findings", then the `Next:` line verbatim |
| 07:09:12 | Run `58f6fa2c` succeeds; 07:09:22 MAN-395 `done` |

The answer reached the agent in the same turn: the run that made the call (`58f6fa2c`) is the
run that quoted the workflow id and status in its comment and then finished.

## What Mandate received

```json
{"initiative": "INIT-POC-061", "step": "write-outline", "handoff_path": "docs/outline/INIT-POC-061.md",
 "caller": {"x-paperclip-agent-id": "ea6d118b-e4f2-53a0-90ec-2551c6eadf8a",
            "x-paperclip-company-id": "b89d96e4-3003-41cc-b62a-82169d2bb9e5",
            "x-paperclip-issue-id": "b6a39ce7-dc58-4e89-b2a7-70401f30fef3",
            "x-paperclip-run-id": "58f6fa2c-329d-4d16-9a09-4a8bd243e6e2",
            "x-paperclip-correlation-id": "e353d4d7-c9fd-4385-92a1-982462ab7355"}}
```

The caller headers come from the connection's `headerPolicy.metadata.forward` (company, agent,
issue, run, correlation id). They replace the forge-call JWT of PoC 5 for identifying the caller.
The Update's result, as the workflow's `handoffs` query returns it:

```json
{"status": "accepted", "refusal": "", "check_duration_ms": 556,
 "handoff_path": "docs/outline/INIT-POC-061.md",
 "next_lines": ["Next: /commit-workspace → (optional: /sign-gate outline (intent-decider) on a pull request) → /write-prd INIT-POC-061 (product-manager)"]}
```

## Tool timeout

- The gateway's default tool timeout is 10 s; a caller can raise it to at most 60 s
  (`server/src/services/tool-gateway.ts`, `DEFAULT_TOOL_TIMEOUT_MS = 10_000`, clamp at 60 000).
- Measured: check.py 314 ms (FAIL, missing artifact) and 556 ms (PASS, 260-line outline); a whole
  gateway invocation 441 ms and 630 ms. The handoff's judgement fits the default with a wide margin.
- Not yet measured: the G4 handoff adds a forge commit, a re-check at H and possibly opening a PR
  inside the same call. That is GitHub-bound and could approach 10 s; G4 must either keep the
  Update's synchronous part to the judgement (answer `accepted`, then publish in a workflow
  activity) or measure it against the limit.

## Persona overrides (D5, declared)

Backups in the container: `/paperclip/poc-backups-20261209/pm-ea6d118b-AGENTS.md` (sha256
`6008ef8c...`) and `/paperclip/poc-backups-20261209/spm-7ac7fb20-AGENTS.md` (sha256 `336b969b...`).
These are the restored rc.7 library personas. Applied through Paperclip's instructions API as
revisions (new sha256 `cdba8b3d...` PM, `1cb2a3aa...` Senior PM).

- PM, the handoff (new in this PoC): when `check.py` prints PASS, call Mandate's `handoff` with
  `initiative`, `step` and `handoff_path`; on `refused`, fix every finding and call again; on
  `accepted`, post the answer on the step issue and `paperclip_finish` `done`.
- PM, asking (the PoC 3 override, proven 8 Dec): each question as a child issue assigned to the
  Senior PM, blocking the step, then `paperclip_block`. This replaces "end the turn with no tool
  call after the body", which Paperclip's turn contract does not allow.
- Senior PM, answering (the PoC 3 override): answer an assigned question issue with a comment
  starting `Answer:`, then `paperclip_finish` `done`.

The diffs are in `personas/diff-pm-poc6a.patch` and `personas/diff-spm-poc6a.patch`. Restore with `apply_persona.py <agentId> <backup copy>`.

## Findings

1. **Plugin `ctx.http.fetch` refuses private addresses.** `server/src/services/plugin-host-services.ts`
   (lines 106-230 and 1790) blocks loopback, RFC 1918, link-local and ULA addresses for every
   plugin fetch, with no setting to allow them. From the container the host is only
   `host.docker.internal` = 192.168.65.254, so a plugin worker cannot call a private Mandate.
   The connector gateway, by contrast, allows private endpoints when the instance's exposure is
   not `public` (`tool-gateway.ts`, `allowPrivateRemoteEndpoints`). This PoC uses the gateway.
2. **The live events WebSocket refuses a board API key (403).**
   `/api/companies/:id/events/ws` accepts a bearer token only if it is an agent API key
   (`server/src/realtime/live-events-ws.ts`, lines 150-245); without a token it needs a browser
   session. The runner API catalog lists the route as `board_or_agent`. KD chose MCP-first instead
   (no event stream).
3. **Conclusion for W1 and W2: no Paperclip plugin is needed for the handoff.** The tool, its
   access control (install per agent), the caller identity (forwarded headers) and an audit row
   per call (`tool_invocations`) are all native to the connector gateway.
4. A pasted-URL tool with no MCP annotations is classified `risk: read`, so it is allowed without
   review. A tool that should need approval must say so by policy (PoC 6a-2).
5. The access preview `GET /tool-connections/:id/test-agents/:agentId/access` reports the Senior
   PM as `allowed` (`allow_explicit_grant`), although the only install targets the PM. The run
   only gets tools from installs, so this looks like a preview of the policy, not of exposure.
   Not tested live.
6. Update-with-start reaches the Update handler before `run()` starts; the workflow must take its
   input in `@workflow.init` (the first smoke call returned `wrong-initiative` until that fix).
7. The PM asked 4 questions this time (PoC 3 and 4 asked 3): fresh sessions make fresh calls.

## Lab changes

- Temporal namespace `mandate-poc` (retention 7 days); workflows `initiative-INIT-POC-060`
  (smoke, closed) and `initiative-INIT-POC-061` (open, waits on signal `close`).
- Local image `mandate-poc-desk:g0`.
- Paperclip 3190: the "Mandate" application and connection above, its secret
  `f64851bd-307a-4aff-ab09-70296a5fdd22`, one install for the PM; the two persona revisions;
  issues MAN-395 to MAN-399.
- Desk: local branch `initiative/INIT-POC-061` checked out, with the untracked outline. Restore with
  `git checkout develop && git branch -D initiative/INIT-POC-061` and removing the file, before the
  next PoC that needs a clean desk.
- Bearer key `~/.mandate/secrets/poc/handoff-mcp.token` (mode 600, never printed).
- The scratch service runs on the host, `127.0.0.1:8061` (reached from the container as
  `host.docker.internal:8061`).

---

# PoC 6a-2 evidence: a gateway approval as the org ceiling

Live run on 3190, 9 Dec 2026, UTC. Result: **pass.** The PM called Mandate's second tool,
`override_cap`; Paperclip's gateway held it on a native `require_approval` policy and put an
"Approve tool action" card on the step issue; KD approved it in the Paperclip UI; Paperclip then
executed the call; Mandate received it with the approval id and recorded it in the initiative
workflow; the PM was woken, read Mandate's answer and finished.

## Where to look

| What | Where |
| --- | --- |
| Step issue | MAN-401 (`a4d6ce27-2b09-494c-9392-e29f6bcf5509`), http://127.0.0.1:3190/MAN/issues/MAN-401 (staged scenario: a readiness loop at its 5-round cap) |
| Approval card | interaction `221f2f27-726f-4573-8313-96c9e276003f`, `request_confirmation`, "Approve override_cap?", resolver `human_only`, `continuationPolicy: wake_assignee`, no expiry |
| Action request | `eedc5922-781f-4115-be2b-8583490ad67e`, status `executed`, `resolved_by_user_id` `JD2X8dEwXDB6Vdm0I3ymUYZ9YKFviH45` ("Probe Admin", KD's board login), resolved 07:15:56.593 |
| Gateway invocation | `bb4ed76e-f3b6-4b1e-99f7-861ce727111e`: policy `require_approval` (policy `5a814ccd-d9bf-44e7-b50d-04e2989da175`), then `approved`, `succeeded` |
| Policy | "Ask first 06a367f5 override_cap", created by the connection's own `finish` (`askFirstCatalogEntryIds`), selector `catalogEntryId 6ab1557d-8248-44e2-bd4b-cab5923d3714` |
| Workflow | `initiative-INIT-POC-062`, run `01a259a8-ae0f-74fd-9298-0879e49756c6`: http://127.0.0.1:8233/namespaces/mandate-poc/workflows/initiative-INIT-POC-062 (query `overrides`) |
| Access check | MAN-400 (Senior PM), see the findings |

## Timeline (UTC)

| Time | Event |
| --- | --- |
| 07:14:37 to 07:15:00 | MAN-400: the Senior PM's access check (finding 8 below) |
| 07:15:09 | PM persona: one declared line for `override_cap` (diff `personas/diff-pm-poc6a2.patch`) |
| 07:15:20 | MAN-401 opened for the PM; run `b080b968` (assignment) |
| 07:15:28.812 | PM calls `override_cap(INIT-POC-062, write-prd, <its reason>)`. Gateway decision `require_approval`; action request `eedc5922` and card `221f2f27` created. Nothing reaches Mandate |
| 07:15:31 | Run `b080b968` ends normally; MAN-401 goes `in_review` while the card waits |
| 07:15:51 | KD (user `JD2X8dEw...`) opens the issue (`issue.read_marked`) |
| 07:15:56.487 | KD accepts the card (`issue.thread_interaction_accepted`, actor type `user`) |
| 07:15:56.532 | The gateway executes the approved call itself (session `approved-action:eedc5922...`) |
| 07:15:56.564 | Mandate's Update `override_cap` records `override_recorded` with the approval id |
| 07:15:56.593 | Action request `executed`, invocation `succeeded` |
| 07:15:56.657 | PM woken (run `29f1f9de`, automation); it posts Mandate's answer (approval id, recorded time, workflow run id) at 07:16:07 and finishes; MAN-401 `done` at 07:16:13 |

The card was resolved by a person's session (activity actor type `user`), not by a key: the board
key used for setup belongs to a different user ("Mandate provisioner", `NVCFiCsP...`), and the
approve API was not called.

## What Mandate received

Headers forwarded by the gateway on the executed call (no authorization header shown):

```json
{"x-paperclip-gateway-session-id": "approved-action:eedc5922-781f-4115-be2b-8583490ad67e",
 "x-paperclip-agent-id": "ea6d118b-e4f2-53a0-90ec-2551c6eadf8a",
 "x-paperclip-issue-id": "a4d6ce27-2b09-494c-9392-e29f6bcf5509",
 "x-paperclip-run-id": "b080b968-ced7-4b56-adf7-ee8691ef0e71",
 "mcp-name": "override_cap"}
```

The workflow's `overrides` query:

```json
{"status": "override_recorded", "refusal": "", "initiative": "INIT-POC-062", "step": "write-prd",
 "approved_action_request_id": "eedc5922-781f-4115-be2b-8583490ad67e",
 "recorded_at": "2026-12-09T07:15:56.564443+00:00"}
```

The run id in the headers is the run that asked (`b080b968`), not the run that was woken: Paperclip
restores the original identity for the approved execution. The Update refuses a call that carries
no `approved-action:` session (`approval-missing`), so an override never lands without a person's
approval, even if the policy were removed.

## Findings (6a-2)

8. **The Senior PM cannot call Mandate's tools.** The access preview
   (`test-agents/:agentId/access`) said `allowed`, but the effective profile
   (`/tools/profiles/effective/agents/:agentId`) has no Mandate tool for it, and in a live run
   (MAN-400) the Senior PM reported neither `:handoff` nor `:override_cap` in its tool list and made
   no gateway call. The preview shows what policy would decide, not what a run is given; runs get
   tools only from installs. Readiness (G3) should check the effective profile, not the preview.
9. **Execute-on-approve, not agent retry.** `MCP-ACCESS-GOVERNANCE.md` and `MCP-DEMO-SCRIPT.md` say
   the agent retries the call with `approvedActionRequestId`. On this build the signed action
   carries `executionOnApprove: true` and the gateway runs the call itself the moment the card is
   accepted (`tool-gateway.ts`, approved-action session; `doc/idle-approved-tool-recovery.md`).
   The agent never retried; it was woken (`wake_assignee`) after the call had run and read the
   result. Mandate gets the approval id from the forwarded `gateway_session_id` header.
10. **"Remember this action" would widen the approval.** The card offers a scope "This agent may use
    this action with different arguments on this connection" (`rememberActionScope`). Ticking it
    creates a standing trust rule, so later overrides would pass with no person. For ceiling
    tools KD must leave it unticked; G5 should check that no trust rule exists on a ceiling tool,
    or block it with a policy.
11. The card has no expiry (`expires_at` empty) under the wizard-made policy. A ceiling with a
    deadline needs Mandate's own timer (Temporal) or a policy that sets one.
12. Paperclip shows the tool to the approver as `...:override-cap` (underscore turned into a
    hyphen); the agent's own tool name keeps the underscore.

## Lab changes (6a-2)

- Connection "Mandate": new catalog entry `override_cap` (`6ab1557d`), enabled for the PM as
  ask-first; the policy `5a814ccd`; header forwarding now includes `gateway_session_id`.
- PM persona: one more declared line (revision at 07:15:09; diff in `personas/`).
- Issues MAN-400 (Senior PM access check) and MAN-401 (cap override), both `done`.
- Workflow `initiative-INIT-POC-062` (open, waits on signal `close`).

---

# PoC 6a-3 evidence: Paperclip's native task watchdog

Live run on 3190, 9 Dec 2026, UTC. Result: **pass.** A watchdog configured through the native API
caught a false stop on a fresh step, verified it against the evidence, restored a live path, and
on the next stop accepted a real wait that names its owner. No Mandate code ran (the MCP service
saw no call for this initiative).

## Where to look

| What | Where |
| --- | --- |
| Watched step | MAN-402 (`7f682f03-de99-48ec-a5ef-039b11d710ee`), "write-outline: INIT-POC-063 (PoC 6a-3, task watchdog)", http://127.0.0.1:3190/MAN/issues/MAN-402 |
| Watchdog | `67f6240f-fe37-4577-b5f6-b92479a99020`, agent: the Delivery Coordinator (`4a794736`, Haiku), set by `PUT /api/issues/:id/watchdog` with custom instructions (`watchdog_probe.py`) |
| Review task | MAN-403 (`05ced27c-e36c-4100-8275-200f179b223c`), `originKind: task_watchdog`, created by Paperclip |
| Question raised after the re-wake | MAN-404, PM to the Senior PM |

## Timeline (UTC)

| Time | Event |
| --- | --- |
| 07:19:47 | MAN-402 created unassigned (`todo`, so nobody is woken), watchdog set, then the step moved to `in_review` with no reviewer, no outline and no handoff: a staged false stop |
| 07:20:17 | Paperclip: `issue.task_watchdog_triggered` (30 s later, no Mandate code); review task MAN-403 created; the Delivery Coordinator woken (`automation`) with the stop fingerprint |
| 07:20:58 | The watchdog checks the evidence (it read `docs/outline/` on the desk: only `.gitkeep`; no handoff answer on the thread), comments the gap on MAN-402, assigns MAN-402 to the PM |
| 07:20:59 | PM woken by the assignment (run `0769c04f`) |
| 07:21:13 to 07:21:17 | MAN-403 `done`; `issue.task_watchdog_fingerprint_reviewed` |
| 07:21 to 07:22:09 | The PM finds no brief for INIT-POC-063, asks the Senior PM (MAN-404), which answers B: wait for a person to supply the brief |
| 07:22:47 | New stopped state, new fingerprint: the watchdog is woken again on the same review task |
| 07:23:03 to 07:23:12 | The watchdog accepts the wait as real: MAN-402 stays `blocked`, unblock owner `board`, action "post the brief on MAN-402 or name where it lives". It does not reassign again |

MAN-402 is left `blocked` on the board, which is the correct end state for a step without a brief.

## What the watchdog covers, and what it does not (for C7)

| Question | Observed / documented |
| --- | --- |
| When does it fire? | When the whole watched subtree is at rest (done, cancelled, blocked, in review, or waiting on an interaction) with no live run, queued wake or retry, and the stopped state is new (fingerprint). Here: 30 s after the stop |
| Does it re-wake? | Yes, by restoring a live path: it reassigned the step and commented, and the assignment woke the PM natively. It can also reopen, move status, add or clear blockers, create follow-up children, set a monitor |
| Does it judge? | Yes, it is an agent: it read the desk and the thread against the instructions. Mandate's rule ("Mandate never judges") holds because the judging is a role agent's |
| Does it reassign? | Yes, to active same-company agents only |
| Does it escalate, and to whom? | Not to a person. When the wait is real it leaves a waiting disposition naming the owner (here `board`) and the action. It cannot assign a person, approve, or touch anything outside the subtree |
| Does it time out stale work? | No. It fires on rest, not on elapsed time. A step that stays `in_progress` with a live but useless run is the separate active-run watchdog and liveness recovery |
| Does it loop? | It is woken once per distinct stopped state. Each new stop is a new fingerprint, so a flip-flopping step wakes it each time; there is no cap |
| Scope | Opt-in per issue, one watchdog per watched issue, its subtree only |

So for C7 Mandate still owns:
- configuring a watchdog on each step it opens (intake and the router), with instructions from the pin (what proves the step: the artifact on the desk and an `accepted` handoff);
- **time**: a durable Temporal timer per step, for a step that is waiting legitimately but too long, or stalled while technically live;
- **escalation to a person** (D20): when a step waits on `board`, Mandate turns it into the ceiling (an ask-first tool or a child issue to the ceiling person) and bounds the wait.
Mandate does not need its own re-wake comment or stuck-step classifier: the watchdog does both natively.

## Findings (6a-3)

13. **The watchdog's reassign tool was refused; its fallback dropped the version guard.** From the
    watchdog run `ff869486` (`heartbeat_run_events` and `result_json.apiToolReceipts`):
    - 07:20:41 and 07:20:47: `mcp__paperclip__reassign_task` on MAN-402 failed twice with
      `paperclip_runner_reassignment_state_denied` ("Paperclip semantic operation failed"). The
      tool refuses to reassign an issue in this state (`in_review`, unassigned), although the
      watchdog contract lists reassignment as allowed.
    - Then `call_api PATCH /api/issues/MAN-402` with `expectedStatusVersion` returned
      **422** "expectedStatusVersion requires a status-only backlog-to-todo promotion".
    - The fallback: the same PATCH without `expectedStatusVersion` returned 200 and wrote
      `status in_review -> todo`, `assigneeAgentId null -> PM (ea6d118b)`, `statusVersion 1 -> 2`
      (activity `issue.updated` at 07:20:58.871, `authorizationReason allow_company_agent`). No
      other write happened in between, so nothing was lost here, but the update was not
      compare-and-set: a concurrent change would have been overwritten. Report upstream: the
      reassign tool and the version guard should both work for a watchdog's reassignment.
14. It followed the evidence over the custom instructions on the second stop (the instructions
    said "reassign to the PM"; it kept the real wait instead and said so). Custom instructions
    narrow; they do not force a mutation.
15. The second wake listed "No leaf issues found" in its stopped leaves although MAN-402 was the
    stopped leaf. Cosmetic in the wake text; the decision was correct.

## Lab changes (6a-3)

- Watchdog `67f6240f` on MAN-402 (still active); issues MAN-402 (blocked on the board), MAN-403
  (done), MAN-404 (done). The desk is unchanged (`develop`, clean).
- Desk reset before PoC 6: the `initiative/INIT-POC-061` branch deleted and its untracked outline
  removed (a copy is kept outside the repo in the session scratchpad).

---

# PoC 6b: the org ceiling, covered by 6a-2

KD treats PoC 6b as covered by 6a-2 (escalation to KD as an ask-first approval).

| 6b point (tracker) | Proved by 6a-2? |
| --- | --- |
| A capped loop or override becomes something assigned to KD in Paperclip | **Yes, as a native approval card**, not an issue assigned to KD: the card sits on the step issue, `human_only`, and KD approved it in the UI (MAN-401) |
| KD answers, and the workflow resumes | **Partly.** Mandate's workflow recorded the approved override with its action request id, and the agent resumed. The workflow did not branch: there is no "rejected" path yet |
| The workflow resumes **the right branch** | **Not proved.** A rejection was not exercised (what reaches Mandate on `Reject action`: likely nothing, since a rejected call never runs). G5 must decide how Mandate learns of a rejection or a long wait (a Temporal timer, or the step's watchdog seeing a refused stop) |
| The ceiling is a person, not an agent | **Yes.** `human_only` resolver; resolved by KD's user session |
| Escalation with a deadline | **Not proved.** The card has no expiry (finding 11); a Temporal timer is needed |
