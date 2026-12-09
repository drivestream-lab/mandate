# PoC 6 evidence (G0 scratch)

All times are UTC, 9 Dec 2026. Paperclip 3190, company `b89d96e4-3003-41cc-b62a-82169d2bb9e5`.
Temporal `mandate-poc` namespace, task queue `mandate-poc-g0-6`, UI http://localhost:8233.

## Part 1: read-only GitHub MCP, and the kill assumption fires on #1873

### Why not Paperclip's managed GitHub connection

- On this instance the gallery's GitHub entry offers only `mcp-key`, a static personal access
  token for `api.githubcopilot.com/mcp/`. Managed GitHub is Paperclip Cloud's own GitHub App
  (`oauth.strategy: paperclip_cloud_connector`, profile `github.code`). It needs Cloud enrollment,
  and `GET /api/tools/oauth/cloud-connector/enrollment` answers `not_configured`. It cannot take
  one of our Apps.
- **Ruled out because it puts the token in agent processes.** For a managed GitHub connection
  Paperclip projects `GH_TOKEN`, `GITHUB_TOKEN` and a git credential helper into the agent's child
  process (`/app/doc/connections/GITHUB.md`, "Run projection"). An agent could then write with
  `gh api` or `git push` and bypass the gateway's read-only policy. That breaks "agents never
  hold GitHub credentials".
- The "GitHub Code Review Bot" entry takes an App id and key, but it is a webhook review channel
  for one agent with comment and review tools, not read tools for several roles.

### What runs instead (KD's option 2)

| Item | Value |
| --- | --- |
| Server | GitHub's official `github-mcp-server` v2.3.0, image `ghcr.io/github/github-mcp-server@sha256:f8ee4dedc7d5c8cb32854ab91cc92a31c55a8a5510708cf8742e9f9427588ca6` (revision c6b6295) |
| Flags | `http --read-only --toolsets=repos,pull_requests,issues,actions`, container `mandate-poc-github-mcp` on 127.0.0.1:8083 |
| Identity | `mandate-test-3` (App 6004140), installation token minted by Mandate (`github_app.installation_token`), cached and re-minted when under 10 minutes remain. The server takes the token per request in `Authorization`, so a fresh token needs no restart |
| Front | `mandate_service.py` route `/github/mcp`: checks Paperclip's bearer key, swaps in the App token, forwards `mcp-*` headers, streams the answer back. The token never leaves the Mandate process |
| Route chosen | A second Paperclip connection, "Mandate GitHub (read-only)" `2cb78ec9-6086-44c2-8af5-faf0cfb1c733`, link `http://host.docker.internal:8061/github/mcp`. Simplest native route: GitHub's own tool names, schemas and `readOnlyHint` annotations reach Paperclip unchanged, so its risk classification and catalog work as for any app; proxying the 25 tools through Mandate's own `/mcp` would mean re-declaring each one |
| Catalog | 25 tools, all classified `read` / read-only by Paperclip: `actions_get`, `actions_list`, `get_commit`, `get_file_contents`, `get_job_logs`, `get_label`, `get_latest_release`, `get_release_by_tag`, `get_tag`, `issue_read`, `list_branches`, `list_commits`, `list_issue_fields`, `list_issue_types`, `list_issues`, `list_pull_requests`, `list_releases`, `list_repository_collaborators`, `list_tags`, `pull_request_read`, `search_code`, `search_commits`, `search_issues`, `search_pull_requests`, `search_repositories` |
| Gateway policy | `mandate-github-read-only` `0baf762c-234c-420b-bd65-90ae6694a91e`: `block`, priority 0, selectors `{connectionId: 2cb78ec9...}`, conditions `{risk: {isWrite: true}}` (write, destructive, medium, high and critical risk), for every actor |
| Access by role | Profile "Mandate GitHub (read-only)" `770a2069-ed73-435c-bee6-e0640665c79d` (the 25 entries, default deny), bound to the Tech Lead `19c47662`, the PM `ea6d118b` and the decider (Head of Product) `def2f2fd`; installs for the same three. The Senior PM and the others get nothing (effective profile checked) |

Mandate's own connection "Mandate" `06a367f5` now has three tools: `handoff` and `override_cap`
in the PM's profile `e17f53fb` (unchanged), and `sign_gate` (`00d95caa`) only in the new
profile "Mandate: intent-decider" `1080215b-f410-40d9-93ef-bd5540fadf62`, bound to the decider.
Effective profiles after the fix: PM `handoff, override_cap` plus the 25 GitHub reads; decider
`sign_gate` plus the 25 reads; Tech Lead the 25 reads only.

### Persona change (declared override, D5)

The decider (Head of Product `def2f2fd`) gets one bullet: give the decision with Mandate's
`sign_gate` tool and post its answer on the issue (`personas/diff-hop-poc6.patch`). Backup
`/paperclip/poc-backups-20261209/hop-def2f2fd-AGENTS.md`, sha256 `0852d7d9...`; new sha256
`95c3c94c...`, applied through `PUT /agents/:id/instructions-bundle/file` with `baseHash`. The PM
and Tech Lead personas are unchanged (the PM already asks through child issues and calls
`handoff`, PoC 6a).

### A write is refused at both layers (07:48 to 07:52)

1. **Server (`--read-only`).** Through Mandate's front, `create_branch` on
   `drivestream-lab/mandate-sandbox-svc` gets MCP error `unknown tool "create_branch"`: the
   read-only server does not register write tools at all.
2. **Gateway.** `POST /api/companies/:id/tools/policy/test` as the Tech Lead, connection
   `2cb78ec9`: `create_branch` → `deny`, `deny_default`, "No effective tool profile, grant, or
   allow policy permits this call"; `get_file_contents` → `allow`, `allow_profile`. The block
   policy stands behind the profile for any write tool that ever reaches the catalog (a catalog
   refresh adds new tools to the app profile, see finding 3); `policy/test` cannot exercise it
   without a write-classified catalog entry, and the catalog has none.

### The real loop on INIT-MANDATE-901 (07:50 to 07:54)

The desk was put on `initiative/INIT-MANDATE-901` at the PR head `0574ae2` by Mandate before the
step opened. Step issue MAN-405 (`a838c473`), assigned to the PM.

| Time | Issue | What happened |
| --- | --- | --- |
| 07:50:00 | MAN-405 | PM step opened: confirm ASM-01, fold it into the PRD, check, `handoff` |
| 07:50:42 | MAN-406 (`a232bc56`) | The PM asked the Tech Lead as a child question issue that blocks the step |
| 07:50:50 to 07:51:21 | MAN-406 | The Tech Lead read `mandate-sandbox-svc` `develop` through the GitHub MCP, 17 calls: `get_file_contents` on `/`, `Dockerfile`, `Makefile`, `docker/`, `.github/`, `docker/mandate-sandbox-svc/entrypoint.sh`, `docker/docker-compose.yml`, `.github/workflows/ci.yml`, `src/app.py`, `pyproject.toml`, `src/api/health/health_router.py` and folders; two `search_code`. Each call reached Mandate's front with the caller's agent `19c47662`, issue `a232bc56` and run ids forwarded by the gateway |
| 07:51:47 | MAN-406 done | **ASM-01 is false.** "The build of `mandate-sandbox-svc` sets neither the git commit nor the version": no build args or labels in the Dockerfile, no `.git` in the image, the entrypoint sets nothing, CI is a placeholder, `version = "0.1.0"` is hard-coded in `pyproject.toml` and `create_app()`, `/health` reports no version. Recommended B, confidence high; limits stated (only `develop` at `f1b0e209`, no org-level CI) |
| 07:52:37 | MAN-405 | The PM applied ASM-01's default-if-false: stopped the revision, did not edit the PRD, asked the Senior PM (MAN-407) |
| 07:53:24 | MAN-407 (`ea338178`) done | **Senior PM: "C. Reshape the outline on the build fact"**, a declared departure from the default (deploy record or stop), because both named options fail the job; the re-outline starts with a check of builds outside the repo |
| 07:53:45 | MAN-408 (`855478f0`) | The PM opened a Tech Lead check of org-level CI and external builds; the Tech Lead read 20 more files and searches (07:53:54 to 07:54:26), including org-wide `search_code` and `search_repositories` |
| 07:53:50 | MAN-409 (`bb93f1b8`) | The PM asked the Head of Product whether to reshape now or hold; the Head of Product declined to answer because the kind is the PM's (`shape`), as its persona says |

KD's decision (b): #1873 and INIT-MANDATE-901 stay as the evidence that the kill assumption
fired. The walk is not taken back to the outline; #1873 stays open and unsigned. **No gate
signature was attempted on #1873**: its head fails `check.py prd` (`assumption-open-at-gate`), so
`sign_gate` was never called and `mandate/gate-decision` was never posted on it. MAN-405 is left
blocked on MAN-408 and MAN-409 to finish its turn naturally.

### Findings

1. **Managed GitHub would give agents the token** (above). Ruled out for Mandate.
2. **github-mcp-server 2.3.0 speaks MCP 2026-07-28 and needs the `Mcp-Method` header.** The
   first connect failed with `-32020 missing required Mcp-Method header` because the front
   forwarded only a fixed header list. A front must forward every `mcp-*` header.
3. **A catalog refresh widened the PM's access.** Refreshing "Mandate" after adding `sign_gate`
   put the new tool straight into the PM's app profile `e17f53fb` (link connections are created
   with `quarantineNewEntries: false`, so nothing waits for review), and `PUT /installs` for the
   decider bound that same app profile to the decider. For a moment both the PM and the decider
   held `handoff`, `override_cap` and `sign_gate`. Fixed by deleting the `sign_gate` entry from
   `e17f53fb` and unbinding the decider from it. Mandate's readiness must check every agent's
   effective profile after each refresh and install, and connections should quarantine new tools.
4. **The gateway's tool timeout is set by the caller**, 10 s by default, at most 60 s; there is
   no per-connection setting. `sign_gate` therefore waits 8 s for the gate visit and otherwise
   answers `in_progress` and posts the result on the caller's issue when the visit ends.
5. **Failed connects leave hidden drafts.** Two failed `apps/connect` calls left draft
   connections `0d175ab6` and `8c364323` that the connection list does not show and
   `DELETE /tool-connections/:id` answers 404 for.
6. **`search_code` was incomplete** with the App's installation token (the Tech Lead noted the
   result was not evidence either way). It read files directly instead.
7. **Pin: after the drop, the gate can only be re-read at the facts-head.** On a scratch copy
   with ASM-01 confirmed, `check.py prd` passes at H, but at H′ (after dropping
   `docs/readiness/INIT-MANDATE-901/`) it fails `promote-without-readiness`; only
   `--ref H` passes. So a push after the approval that changes a gated file can never be
   honestly re-signed. Mandate re-signs after a push only when every gated artifact is
   byte-identical to the facts-head, and refuses otherwise (`gated-artifact-changed-after-drop`).
