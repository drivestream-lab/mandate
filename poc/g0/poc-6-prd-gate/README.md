# PoC 6: the PRD gate on mandate-sandbox-meta #1873, MCP-first (G0 scratch)

Scratch code for G0 Phase 1. Deleted in G2 when the foundation replaces it. Never in `src/`.

## What it proves

- A real loop closes the gate's open assumption: the PM asks the Tech Lead (a child issue), the
  Tech Lead reads `mandate-sandbox-svc` through read-only GitHub tools, the PM folds the answer
  into the PRD and calls `handoff`; Mandate's forge (mandate-test-2) commits it to the pull
  request in a workflow activity after `accepted`.
- The decider (Head of Product) calls `sign_gate`; Mandate runs one `GateWorkflow` child per gate
  visit as the gate App (mandate-test): drop, re-check at the facts-head, `attest.py`, the Approve
  review with the attestation, labels and the `mandate/gate-decision` status.
- A staged forge push after the approval is dismissed by GitHub, and a second visit re-signs.
- Agents read GitHub through GitHub's official `github-mcp-server` in `--read-only` mode, fronted
  by Mandate, on mandate-test-3. The GitHub token never reaches Paperclip or an agent.

## Parts

| File | What |
| --- | --- |
| `mandate_service.py` | One process: Mandate's MCP server at `/mcp` (`handoff`, `sign_gate`, `override_cap`), the GitHub MCP front at `/github/mcp`, and the Temporal worker |
| `workflows.py` | `InitiativeWorkflow` (handoff Update, forge commit after accepted, `sign_gate` Update, staged push) and `GateWorkflow` (sign-gate rule 12) |
| `activities.py` | check.py and attest.py on the desk, commits through the Apps (Git Data API), PR status, review, labels |
| `github_app.py` | Installation tokens for Mandate's four Apps, cached and re-minted 10 minutes before expiry |
| `register.py` | Paperclip set-up: the GitHub connection, the write-block policy, the decider's tool profile, installs |
| `open_steps.py` | The PM's step issue and the decider's gate issues |
| `apply_persona.py`, `personas/` | The decider's declared persona override (D5) |
| `Dockerfile.desk` | Desk runner image: python, git and gh (attest.py asks gh for the PR head) |

## Run

```sh
# the read-only GitHub MCP server (pinned image digest, v2.3.0)
docker run -d --name mandate-poc-github-mcp --restart unless-stopped -p 127.0.0.1:8083:8082 \
  ghcr.io/github/github-mcp-server@sha256:f8ee4dedc7d5c8cb32854ab91cc92a31c55a8a5510708cf8742e9f9427588ca6 \
  http --read-only --toolsets=repos,pull_requests,issues,actions
docker build -t mandate-poc-desk:g0-6 -f Dockerfile.desk .
ln -sfn ../poc-6a-mcp-handoff/.venv .venv     # mcp, temporalio, httpx, uvicorn, pyjwt[crypto]
env -u GITHUB_TOKEN -u GH_TOKEN nohup .venv/bin/python mandate_service.py > service.out 2>&1 &
```

Secrets are read from files only: `~/.mandate/secrets/{test,test-2,test-3}/` (App keys),
`~/.mandate/secrets/poc/handoff-mcp.token` (Paperclip's key for Mandate's endpoints) and
`~/.mandate/lab/w2/provisioner.key` (the board key for the set-up scripts).
