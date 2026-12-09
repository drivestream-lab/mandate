# ADR-004: Mandate as an MCP server, and agent tool access

- Date: 9 Dec 2026
- Plan: D3, D21, D23, D24; components C1, C3, C5, C6
- Learnings: A1 to A5, B1, B3, C1 to C3, D1, D2

## Context

G0 proved that agents reach Mandate as an MCP server behind Paperclip's connector gateway, which gives the tool, access per agent (installs and tool profiles), the caller's identity (forwarded headers) and an audit row per call (A1). A plugin cannot reach a private Mandate and the events socket refuses a board key (A2, A3). A tool with no MCP annotations is rated `read` and passes without review (A5). Paperclip's managed GitHub connection puts `GH_TOKEN` into agent processes (B1). GitHub's official `github-mcp-server --read-only`, fronted by Mandate with `mandate-test-3`, gave agents safe reads (PoC 6).

## Decision

**No plugin and no event stream.** Mandate exposes two MCP connections to Paperclip, each registered through the native connector flow:

| Connection | Endpoint (API process) | Tools |
| --- | --- | --- |
| **Mandate** | `/mcp`, streamable HTTP | Mandate's own tools: `handoff`, `ask` and `authorise` (G4, ADR-007); `sign_gate` (G5); the ceiling tools such as `override_cap` (G5); later tools are added by the ADR that needs them |
| **Mandate GitHub (read-only)** | `/github/mcp` | GitHub's own read tools, unchanged: `github-mcp-server` in `--read-only` mode with a pinned image digest and a fixed toolset list, run by Mandate as a sidecar |

**The GitHub front.** `/github/mcp` checks the connector's bearer token, swaps in a `mandate-test-3` installation token minted per request window, forwards every `mcp-*` header (B3), and streams the answer back. The token never leaves the Mandate process. A gateway `block` policy on the connection refuses every write-risk tool for every actor, so a write is refused by the server and by the gateway. `search_code` is incomplete with an installation token; personas read files directly (B3).

**Every Mandate tool carries an explicit policy** (A5): MCP annotations that state its risk, and a gateway policy. Working tools (`handoff`, `ask`, `authorise`, `sign_gate`) are `allow`. Ceiling tools are `require_approval`: Paperclip opens an Action Request card, and on a person's approval Paperclip executes the call itself and forwards `approved-action:<id>` (D1, ADR-010).

**Access by role.** Each role gets a tool profile (default deny) on each connection, bound per agent with an install (C1). As walked in G0: PM `handoff` and the ceiling tool `override_cap` plus GitHub reads; the gate's decider `sign_gate` plus GitHub reads; Product Reviewer `handoff`; Tech Lead GitHub reads; Senior PM none. The declared profile per role is part of the hiring manifest (ADR-009), and readiness checks the effective profile, never the access preview (C2, C3).

**Mandate checks the caller too.** The gateway forwards company, agent, issue, run and gateway session ids. Mandate accepts them only with the connector's bearer token (ADR-005), and its Update validator (ADR-003) refuses a call whose caller is not entitled to it: `handoff` only from the agent assigned to the named step issue, `sign_gate` only from the gate's holder, `ask` only from the asking step's assignee, `authorise` only from the pin's authoriser at that node. A refusal is typed and recorded.

**The Update and timeout model** is ADR-003's: answered inside the gateway's tool timeout (10 s default, 60 s at most), slow work queued and reported on the caller's issue.

## Consequences

- Agents never hold a GitHub credential (B1); their reads go through Mandate with an App identity and their writes are Mandate's (ADR-007, ADR-008).
- A catalog refresh can widen access (C3), so Mandate re-checks effective profiles after every refresh and install (ADR-009).
- A plugin is reconsidered only if a later wave needs a panel that the operator surface (C9) cannot give.

## Out of scope

- Hiring and profile checks (ADR-009); the ceiling's approval flow (ADR-010); the App identities (ADR-005).
- The context service of the earlier design (codebase context for agents); it is planned in a later wave if needed.

## Open questions

1. **How answers reach Mandate.** Without an event stream, Mandate learns only from tool calls, GitHub events and timers. Some answers matter to Mandate: the authoriser's yes at an `open_pr` node, an owner's answer to a question (for the ledger), a person's answer on an escalation, and a rejected approval card. Options: (a) dedicated tools for agents (for example `authorise`, `answer`), and people answer through Paperclip approvals that Mandate reads on its timer; (b) Mandate reads the issue state when the next tool call or timer fires; (c) a plugin or event stream (ruled out by A2, A3). Recommendation: (a) for anything that triggers an action (the authorisation), (b) for ledger-only records. ADR-007 and ADR-010 follow this recommendation; it needs a proof on 3190 in G4 or G5 before code.
