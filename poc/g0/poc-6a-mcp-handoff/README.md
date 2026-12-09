# PoC 6a-1: the Mandate handoff as an MCP tool and a Temporal Update

Scratch code for wave G0 (plan section 9). Deleted in G2 (`docs/plan/todo.md`, Phase 3 clean-up).
Not part of `src/`, not checked by `make check`.

## What it proves

An agent on Paperclip hands off a finished step by calling a Mandate tool, natively, with no
Paperclip plugin:

1. Mandate serves an MCP server (streamable HTTP, official `mcp` Python SDK) with one tool,
   `handoff(initiative, step, handoff_path)`, behind a bearer key.
2. The server is registered on Paperclip 3190 through the native connector flow
   (`tools/apps/connect` with the pasted URL, then `finish` with access for the PM agent only). The
   connector gateway reaches it on the private address `host.docker.internal:8061`, because the
   instance's exposure is `private`.
3. The gateway forwards who called (company, agent, issue, run) as metadata headers
   (`headerPolicy.metadata.forward` on the connection).
4. Each call becomes a Temporal **Update** (`handoff`) on the initiative's workflow
   (`initiative-<id>`, namespace `mandate-poc`), started on first use (update-with-start). The
   Update runs the pin's `check.py <step> <id> --json` on the desk (an activity, in a scratch
   container with the desk volume mounted read-only) and returns `accepted` or a typed refusal
   (`check-failed`, `handoff-path-mismatch`, `unknown-step`, `wrong-initiative`) with findings.
5. The answer reaches the agent in the same turn, as the tool result.

## 6a-2: a gateway approval as the org ceiling

A second tool, `override_cap(initiative, step, reason)`, is enabled for the PM as ask-first
(`register_connector.py ask-first`), which makes Paperclip create a native `require_approval`
policy for it. The agent's call opens an Action Request with an "Approve tool action" card on its
step issue. Once a person approves, Paperclip runs the call (execute-on-approve) and forwards the
session `approved-action:<actionRequestId>`; the Update `override_cap` records the override with
that id and refuses a call without one. `access_probe.py` checks whether an agent with no install
can call Mandate's tools; `open_override_step.py` opens the staged cap-override step.

## 6a-3: the native task watchdog

`watchdog_probe.py` creates a step, puts Paperclip's task watchdog on it (`PUT
/api/issues/:id/watchdog`, the Delivery Coordinator as watchdog agent) and leaves the step in a
false stop. Paperclip does the rest; no Mandate code runs.

## Files

| File | Role |
| --- | --- |
| `handoff_service.py` | The MCP server, the bearer guard and the Temporal worker, in one host process |
| `initiative_workflow.py` | `InitiativeWorkflow` (Update `handoff`, query `handoffs`, signal `close`) and the `run_check` activity |
| `register_connector.py` | Native connector setup: `connect`, `finish`, `ask-first`, `forward-context` |
| `apply_persona.py` | Applies a declared persona override (D5) through the instructions API, as a revision |
| `open_step.py` | Opens the write-outline step issue for the PM |
| `open_override_step.py` | Opens the staged cap-override step (6a-2) |
| `watchdog_probe.py` | Sets a task watchdog on a fresh step and stages a false stop (6a-3) |
| `access_probe.py` | Asks an agent whether Mandate's tools are in its run (6a-2) |
| `watch_step.py` | Prints the step issue's status changes |
| `paperclip_api.py` | Tiny REST helper; reads the board key from its file |
| `Dockerfile.desk` | Desk runner image (`mandate-poc-desk:g0`): python and git |
| `requirements.txt` | The service's own dependencies (its own `.venv`) |
| `EVIDENCE.md` | The live run: ids, timestamps, results, findings |

## How to run

```bash
cd poc/g0/poc-6a-mcp-handoff
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
docker build -t mandate-poc-desk:g0 -f Dockerfile.desk .
# Temporal namespace (once): temporal operator namespace create -n mandate-poc --retention 7d
# Bearer key for the MCP server (once, never printed):
#   ~/.mandate/secrets/poc/handoff-mcp.token  (mode 600)
nohup .venv/bin/python handoff_service.py > service.out 2>&1 &
.venv/bin/python register_connector.py connect                 # prints connectionId, catalog ids
.venv/bin/python register_connector.py finish <connectionId> <catalogEntryId>
.venv/bin/python register_connector.py forward-context <connectionId>
# Persona overrides (back up first; see EVIDENCE.md), then prepare the desk branch
# initiative/<id> on the desk and open the step:
.venv/bin/python open_step.py INIT-POC-061
.venv/bin/python watch_step.py MAN-395 1800
```

The service log is `service-log.jsonl` (not committed; the relevant lines are in EVIDENCE.md).
Stop with `pkill -f handoff_service.py`.

## Limits (scratch)

- No commit, no PR, no routing, no ledger: only the judgement and its answer.
- The agent's own check.py run and Mandate's are both on the working tree; the judge of record at
  a committed head comes with the forge (G4).
