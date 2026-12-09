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

| 07:54:51 | MAN-408 done | Tech Lead: nothing in `mandate-sandbox-svc` at `develop` `f1b0e209` injects a commit or version; whether an external pipeline does is unknown (it could not read the org-level `.github` repo) |
| 07:54:18 | MAN-409 | **Decision ownership held natively.** The Head of Product declined to answer: the question's decision line makes the shape a `product-manager` kind, and the Head of Product owns no pm kinds, so it sent the question back to the PM without recommending an option |
| 07:58 | MAN-409 done | **KD answered as a person: "Go ahead with A"** (reshape the 901 outline now, on the Tech Lead's evidence). 901 continues by a person's decision |
| 07:59:37 | MAN-405 | The PM could not find the 901 outline: the shared desk was on the 902 branch at that moment (design finding 8). It asked the Senior PM where the brief is (MAN-411) and did not rebuild it from the PRD |
| 08:01:03 | MAN-405 | After the desk was put back on 901 the PM found the brief and the outline, and asked the Senior PM (MAN-414) whether on-call needs the running commit (a build change), the deployed commit, or both in stages |

KD's decision (b): #1873 and INIT-MANDATE-901 stay as the evidence that the kill assumption
fired. The walk is not taken back to the outline; #1873 stays open and unsigned. **No gate
signature was attempted on #1873**: its head fails `check.py prd` (`assumption-open-at-gate`), so
`sign_gate` was never called and `mandate/gate-decision` was never posted on it. 901 goes on natively
under KD's answer; Mandate does not steer it, and #1873 stays unsigned.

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
8. **Design finding (C1/ADR-006): desks are per initiative.** The desk was one checkout
   (`/desk/mandate-sandbox/mandate-sandbox-meta`). At 07:57:50 Mandate's forge moved it to
   `initiative/INIT-MANDATE-902` to start the gate walk, while 901 had just been resumed by KD's
   answer at 07:58. From 07:58 the same PM agent worked MAN-405 (901) and MAN-410 (902) on that
   one checkout; at 07:59:37 the 901 PM reported that the outline was missing, because the 902
   branch does not have it. Nothing was written to the wrong branch, and Mandate's forge would
   have refused a mixed commit (`paths-outside-step`), but both walks would have stalled. Fix
   (KD, 08:00): one git worktree per initiative at `/desk/mandate-sandbox/<id>` on
   `initiative/<id>`, with the pin submodule initialised from the clone's copy (`--reference`).
   The shared path went back to `initiative/INIT-MANDATE-901` at `0574ae2` (clean, files intact:
   `docs/prd/INIT-MANDATE-901.md`, `docs/readiness/INIT-MANDATE-901/{questions,report}.md`);
   902 moved to `/desk/mandate-sandbox/INIT-MANDATE-902`, announced by one Mandate comment on
   MAN-410 (08:00:32). Mandate's activities now take the desk from the initiative
   (`activities.desk_for`), and `start_branch` creates the worktree. 901 keeps the clone's path
   because its open issues name it.

## Part 2: the gate walk on a fresh initiative, INIT-MANDATE-902

Brief: an unknown route on `mandate-sandbox-svc` answers FastAPI's default 404
`{"detail": "Not Found"}`; testers want the 404 to name the method and path they asked for.
Desk `/desk/mandate-sandbox/INIT-MANDATE-902` (its own worktree), branch
`initiative/INIT-MANDATE-902`, workflow `initiative-INIT-MANDATE-902`.

### Persona changes (declared overrides, D5)

- Product Reviewer `86e04aad` (runs `run-readiness`): (1) hand off with `handoff`
  (`personas/diff-reviewer-poc6.patch`); (2) ask each question as a child issue assigned to its
  owner, blocking the step, then `paperclip_block` (`personas/diff-reviewer-poc6-questions.patch`),
  the same override the PM has had since PoC 6a. Backup
  `/paperclip/poc-backups-20261209/reviewer-86e04aad-AGENTS.md` (sha256 `b4400a82...`), now
  `70972e84...`. Access by role: profile "Mandate: step owner (run-readiness)" `b897d7a5` with
  `handoff` only, bound to the reviewer.

### Walk so far (rounds as the agents ran them)

| Issue | Agent | Step | Result | Forge (mandate-test-2) |
|---|---|---|---|---|
| MAN-410 | PM | write-outline (Q1 MAN-412, Q2 MAN-413 to the Senior PM) | handoff accepted 08:02:03 | `e02beeb` pushed |
| MAN-416 | Head of Product | outline decision (advisory) | approve with comments 08:03:15 (C6 timing, adjacency to 009, echoed text) | none (decision only) |
| MAN-418 | PM | write-prd, candidate 1 | handoff accepted 08:06:31 | `13cf1e4` pushed |
| MAN-419 | Product Reviewer | run-readiness round 1 (Q1 to Q3: MAN-420 to MAN-422) | handover no; R5, R9, R15 material FAIL; V4, H1 critical; revise | `22cca71` pushed |
| MAN-423 | PM | write-prd revise | handoff accepted 08:32:32 | refused (finding 9) |
| MAN-424 | Product Reviewer | run-readiness round 2 (Q4: MAN-425) | handover no; R9 (Q4 not folded); revise | refused (finding 9) |
| MAN-426 | PM | write-prd revise | handoff accepted 08:39:40 | refused (finding 9) |
| MAN-427 | Product Reviewer | run-readiness round 3 | handover yes; action promote; handoff accepted 08:52:32 | refused (correctly: the PRD was still uncommitted); then `1fd67a2` catch-up (PRD and readiness, after the fix) |
| MAN-430 | PM | write-prd promote (candidates and outline dropped, `drop-at: promote`) | handoff accepted 08:55:19 | refused (finding 13), then `01d3519` |
| MAN-431 | Senior PM | prd-pr-action authorisation (`authorization: explicit`) | **hold** 08:57:44: readiness condition 4 (ASM-01 confirmed by the Platform engineer) not met | none |
| MAN-432 | Tech Lead (owner of mandate-sandbox-svc) | check ASM-01 with GitHub reads | **not confirmed** 08:58:38: no repo code makes the unknown-route 404 (framework default); a `StarletteHTTPException` handler or catch-all route would also touch other errors and 405s; `AuthMiddleware` answers 401 before routing for any non-public path; `GET /health` independent. Confidence medium | none |
| MAN-433 | PM | write-prd revise: the PRD's kill rule sends the shape back to the PM (Q7, MAN-434, Senior PM: A) | KD answered 09:06 and corrected at 09:15 (evidence `none`, stage `spike`, option A: Mandate reverts the promote, `a2b7c11`); before that,: route (b), a new candidate with A folded in; ASM-01 restated, due at the spec gate, owner Tech Lead. The PM drafted `docs/prd/INIT-MANDATE-902/2.md` (09:10) and did **not** hand off: blocked on the handoff path and on ASM-01's evidence value | none |
| (Mandate) | forge | revert of the promote, authorised by KD (MAN-433, 09:15) | `a2b7c11` | pushed |
| MAN-433 | PM | candidate 2 (ASM-01 evidence `none`, stage `spike`), handoff accepted 09:18:43 | refused (finding 13), then `05cb6ad` | |
| MAN-435 | Product Reviewer | run-readiness round 4 (Q8 promote question, MAN-436, to the Senior PM; confirmed by the person) | handover yes; action `promote`, n = 2; handoff accepted 09:37:08 | `a1f7a1a` pushed |
| MAN-437 | PM | write-prd promote | handoff accepted 09:39:43; `check.py prd INIT-MANDATE-902` **PASS** at the head `4c470e2` (drop `docs/readiness/INIT-MANDATE-902/`) | `4c470e2` pushed |
| MAN-438 | Senior PM | prd-pr-action authorisation (`authorization: explicit`) | **authorise** 09:40:37 (comment `ae543f54`): promoted, `check.py write-prd` passes, the Q8 conditions hold, ASM-01 is a build gate (spike), not a PR gate | none |
| (Mandate) | forge | prd-pr-action: `open_pr` (pin: `draft: false`, `requires: [title]`, title and `body-from` from the PRD's `handoff.forge`) | PR [#1874](https://github.com/drivestream-lab/mandate-sandbox-meta/pull/1874) opened 09:41:15 by `mandate-test-2[bot]` into `develop`, head `4c470e2`, authoriser recorded in the workflow's `actions` and the PR body; `mandate/gate-decision` absent (no gate yet), so the PR is blocked | |

### Findings from the walk

9. **Mandate bug: the forge refused accepted steps.** `forge_commit` read `git status --porcelain`
   through a helper that strips output, so a modified tracked file (` M docs/prd/...`) lost its
   leading space and the path its first letter (`ocs/prd/...`), which is outside the step:
   `paths-outside-step`. Round 1 passed only because its files were new (`??`). The refusal is
   fail-closed (nothing wrong was pushed), but the round 2 commits are missing from the branch.
   Fixed (`-z`, unstripped). Recovery is one forge commit through the workflow
   (`forge_catchup`, update on `initiative-INIT-MANDATE-902`) for the PRD and readiness as they
   stand after round 3; the round 2 intermediate files are not in the branch history.
10. **Turn-contract gap: a decision-only step cannot finish.** The Head of Product posted its
    outline decision on MAN-416 (comment 08:03:15), but `paperclip_finish` was rejected twice for
    lacking a registered deliverable, so the run did not close formally and MAN-416 is
    `blocked`. The agent created no file to satisfy the check (good). Native fix: the step's
    turn contract should declare its deliverable kind; for a decision step the deliverable is
    the decision comment (or Mandate's recorded decision), so Paperclip's finish should accept a
    comment id or a `deliverable: none` contract. This belongs in Mandate's step definition
    (the router declares it per step), not in the persona.
11. **`walk.py` is scratch router logic (C4).** It watches Mandate's handoff log and opens the
    next PM-lane issue (`write-prd` or `run-readiness`) after each accepted handoff, stopping at
    any other next step. It stands in for Mandate's router, which should open the next step from
    the pin's `Next:` line inside the workflow. It is G0 scratch and is deleted in G2.
12. **One Mandate wake comment on the Product Reviewer.** Before the questions override, MAN-419's
    Q1 ended the turn in chat as the skill says, so the Senior PM was never woken and the step
    sat `blocked`. After the override (D5) one Mandate comment on MAN-419 (08:17:26) asked the
    reviewer to re-ask as a child issue; from then on Q1 to Q4 went natively (MAN-420, 421,
    422, 425). Same root as the PM's PoC 6a override: the skill's chat-only question turn has
    no native owner wake in Paperclip.
13. **Mandate config bug: write-prd's forge paths missed the outline.** The pin's promote drops
    the outline with the candidates (`write-prd` step 6, `drop-at: promote`); Mandate's
    `FORGE_STEPS` allowed only `docs/prd/...`, so the promote commit was refused
    (`paths-outside-step`, fail-closed). Fixed from the pin (the skill beats Mandate's table) and
    re-queued through `forge_catchup`. It recurred for candidate 2 (MAN-433): the PM records
    answers in `docs/readiness/{id}/questions.md` (run-readiness: "the PM answers in
    `questions.md`"; write-prd's `includable` names it), which Mandate's table also missed;
    fixed the same way, then `05cb6ad`. G2's router should derive a step's paths from the pin.
14. **The kill assumption fired again, natively, and the owners held the line.** check.py prd
    failed on the promoted PRD (`assumption-open-at-gate`: ASM-01 due by the prd gate). The
    Senior PM held prd-pr-action on readiness's own condition, and the owner of the service
    found ASM-01 not confirmed with code evidence. No PR was opened on a failing PRD and no gate
    was attempted. The shape went back to the PM, as the PRD's ASM-01 row says.
15. **Pin gap: no path for a new candidate after promote (the PM was right to stop).** The pin
    resolves write-prd's handoff mechanically: `check.py` `check_step` takes "the live one once it
    exists" (`handoff_from: {pass: prd-candidate, findings: prd-candidate, promoted: prd}`), and
    write-prd says "If the live PRD exists and this is not revise-live, do not rewrite it; its
    manifest already carries the baton for `/open-pr`". Revise-live folds only grounding or spec
    answers into the live PRD, with no new candidate and no readiness. So with
    `docs/prd/INIT-MANDATE-902.md` present, `check.py write-prd` validates the live PRD and its
    handoff says `promoted` to prd-pr-action; candidate 2 cannot be handed off or reach readiness.
    This is defined by the pin, not a Delivery Coordinator persona question, and the pin has no
    answer for route (b): a decision for KD, not Mandate.
16. **The evidence rule: ASM-01 is `none`, and `none` cannot be due at the spec gate.**
    `prd-schema.md`: evidence `assumed` is "a belief about people only release can test", and
    `none` is "a checkable fact nobody checked yet". "A kill assumption with evidence `none` is
    confirmed at `promote`, `prd-gate` or `spike`", enforced by prd_lint
    `kill-assumption-after-gate`. ASM-01 (the scoped handler leaves 405, the known-route 404 and
    `GET /health` unchanged) is a checkable fact, so it is `none`. Candidate 2 records `assumed`
    with stage `spec`, which passes lint only because it misclassifies the evidence. KD's
    restatement (kill assumption, due at the spec gate) is not allowed by the pin as written;
    the pin's own stage for "prove it by building it" is `spike`.
17. **A forge action authorised by a person: the un-promote.** KD chose option A (MAN-433,
    09:15). Mandate's forge App (mandate-test-2) made a normal revert commit `a2b7c11` of the
    promote `01d3519` on `initiative/INIT-MANDATE-902` (Git Data API, parent `01d3519`, tree of
    `1fd67a2`, fast-forward only, no force, no history rewrite), with the authoriser named in
    the message. The desk was fast-forwarded (`git merge --ff-only`, which refuses rather than
    overwrite local work). The PM's uncommitted candidate 2 and `questions.md` were checked by
    sha256 before and after and are unchanged. One Mandate comment on MAN-433 (09:18:03) named
    the commit. The pin has no un-promote step; this is a declared Mandate forge action, and G2
    should model it as a person-authorised action with a recorded authoriser.
18. **Mandate must check a person's instruction against the pin.** The 09:06 instruction
    (ASM-01 a kill assumption due at the spec gate) broke the pin's evidence rule (finding 16).
    The PM drafted to it and recorded `assumed` to pass lint, then stopped on the handoff path.
    KD corrected it at 09:15 (evidence `none`, stage `spike`). Lesson for Mandate: before
    relaying a person's answer into a step, run it against the pin's rules (here prd-schema's
    evidence and confirm-by vocabulary, and prd_lint) and send a conflict back to the person
    with the rule quoted, instead of letting an agent bend an artifact to fit.

### Decision (KD, 9 Dec 2026): PoC 7 dropped

PoC 7 (the spec lane) is dropped. It would reuse the mechanisms this PoC proves (step issues,
`handoff`, Mandate's forge, the gate child workflow, `sign_gate`), and the spec lane becomes the
first lane the real Mandate walks in G7. The PM lane on INIT-MANDATE-902 is finished through the
prd gate instead.
