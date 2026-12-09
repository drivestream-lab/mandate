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
