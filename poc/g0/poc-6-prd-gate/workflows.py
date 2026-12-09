"""Workflows for PoC 6 (G0 scratch, deleted in G2).

InitiativeWorkflow: one per initiative. A `handoff` arrives as an Update and is judged by the pin's
check.py; when accepted, the forge commit runs afterwards in the workflow's own loop (an activity
as mandate-test-2), never inside the tool call. A `sign_gate` arrives as an Update from the decider
and runs one GateWorkflow child per gate visit, as mandate-test.

GateWorkflow follows sign-gate rule 12, "drop, then sign": read the facts at the head H, commit the
drop as H', re-check the facts with --ref H, attest on H' with facts-head H, Approve, labels, and
the `mandate/gate-decision` status. A failing check or a refusal posts `failure`; Mandate never
posts `success` on a head whose facts do not pass.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from activities import (
        AttestInput,
        CheckInput,
        CheckOutput,
        DeskSyncInput,
        DiffInput,
        DiffOutput,
        ForgeCommitInput,
        ForgeCommitOutput,
        OpenPrInput,
        OpenPrOutput,
        StartBranchInput,
        GateDropInput,
        GateDropOutput,
        GatePublishInput,
        GatePublishOutput,
        GateStatusInput,
        PrFacts,
        ReviewsOutput,
        StagedPushInput,
        attest,
        desk_diff,
        desk_sync,
        forge_commit,
        forge_open_pr,
        forge_start_branch,
        forge_staged_push,
        gate_drop,
        gate_pr_facts,
        gate_publish,
        gate_status,
        pr_reviews,
        run_check,
    )

ACT = timedelta(seconds=90)
TEMPORAL_UI = "http://localhost:8233/namespaces/mandate-poc/workflows"

# Policy (would be policy YAML in the product): who decides each gate, and what a step may commit.
GATE_DECIDER_AGENT = {"prd": "def2f2fd-5f37-5c67-a1de-86e7f32e5bd0"}  # Head of Product
DECIDER_MODEL = "claude-haiku-5-5"
FORGE_STEPS = {
    "write-outline": ["docs/outline/{id}.md"],
    "write-prd": ["docs/prd/{id}.md", "docs/prd/{id}/", "docs/outline/{id}.md",
                  "docs/readiness/{id}/questions.md"],
    "run-readiness": ["docs/readiness/{id}/"],
}
BASE_BRANCH = "develop"
GATED_PATHS = {"prd": ["docs/prd/{id}.md"]}
PR_FOR = {"INIT-MANDATE-901": 1873}  # PoC 6 part 1; later initiatives record their PR on open_pr


def branch_for(initiative: str) -> str:
    return f"initiative/{initiative}"


@dataclass
class HandoffRequest:
    initiative: str
    step: str
    handoff_path: str
    caller: dict[str, str] = field(default_factory=dict)


@dataclass
class HandoffResult:
    status: str  # accepted | refused
    refusal: str
    initiative: str
    step: str
    findings: list[dict[str, str]]
    next_lines: list[str]
    handoff_path: str
    check_duration_ms: int
    judged_at: str
    forge: str  # queued | none


@dataclass
class SignGateRequest:
    initiative: str
    gate: str
    verdict: str  # approve | refuse
    reasons: str
    caller: dict[str, str] = field(default_factory=dict)


@dataclass
class Attestation:
    head: str
    facts_head: str
    gated_blobs: dict[str, str]


@dataclass
class GateInput:
    initiative: str
    gate: str
    visit: int
    pr: int
    branch: str
    verdict: str
    reasons: str
    decider_agent: str
    previous: Attestation | None


@dataclass
class GateResult:
    status: str  # approved | refused
    refusal: str
    initiative: str
    gate: str
    visit: int
    workflow_id: str
    head: str
    facts_head: str
    findings: list[dict[str, str]]
    accepted_risks: list[str]
    dropped: list[str]
    review_url: str
    comment_url: str
    status_state: str
    labels: list[str]
    attestation: str
    gated_blobs: dict[str, str]


@dataclass
class OverrideRequest:
    initiative: str
    step: str
    reason: str
    approved_action_request_id: str
    caller: dict[str, str] = field(default_factory=dict)


@dataclass
class OverrideResult:
    status: str  # override_recorded | refused
    refusal: str
    initiative: str
    step: str
    approved_action_request_id: str
    recorded_at: str


@dataclass
class StagedPushRequest:
    initiative: str
    path: str
    line: str
    reason: str


@workflow.defn
class GateWorkflow:
    @workflow.run
    async def run(self, g: GateInput) -> GateResult:
        wid = workflow.info().workflow_id
        url = f"{TEMPORAL_UI}/{wid}"
        gated = [p.replace("{id}", g.initiative) for p in GATED_PATHS[g.gate]]

        def result(status: str, refusal: str, head: str, facts: str = "",
                   check: CheckOutput | None = None, **kw: object) -> GateResult:
            base: dict[str, object] = dict(
                status=status, refusal=refusal, initiative=g.initiative, gate=g.gate,
                visit=g.visit, workflow_id=wid, head=head, facts_head=facts,
                findings=check.findings if check else [],
                accepted_risks=check.accepted_risks if check else [], dropped=[],
                review_url="", comment_url="", status_state="", labels=[], attestation="",
                gated_blobs={})
            base.update(kw)
            return GateResult(**base)

        pr: PrFacts = await workflow.execute_activity(gate_pr_facts, g.pr, start_to_close_timeout=ACT)
        h = pr.head_sha
        if pr.state != "open" or pr.draft or "hold" in pr.labels:
            why = "not-open" if pr.state != "open" else ("draft" if pr.draft else "hold")
            return result("refused", why, h)
        await workflow.execute_activity(desk_sync, DeskSyncInput(g.branch, h), start_to_close_timeout=ACT)
        await workflow.execute_activity(gate_status, GateStatusInput(
            h, "pending", f"{g.gate} gate visit {g.visit}: reading the facts", url),
            start_to_close_timeout=ACT)

        # The facts: at H on a first visit; on a re-visit after a push that left every gated
        # artifact byte-identical, at the previous facts-head (the walk papers are dropped by then).
        facts_ref, mode = h, "fresh"
        if g.previous is not None and g.previous.head != h:
            diff: DiffOutput = await workflow.execute_activity(desk_diff, DiffInput(
                g.initiative, g.previous.facts_head, h, gated), start_to_close_timeout=ACT)
            if diff.gated_blobs_head != g.previous.gated_blobs:
                return await self._refuse(g, h, url, "gated-artifact-changed-after-drop", None,
                                          f"A gated artifact changed after the drop: {gated}. "
                                          "The walk papers are gone, so check.py cannot re-read "
                                          "the facts; the gate cannot be re-signed.")
            facts_ref, mode = g.previous.facts_head, "reuse"

        check: CheckOutput = await workflow.execute_activity(
            run_check, CheckInput(g.gate, g.initiative, facts_ref if mode == "reuse" else ""),
            start_to_close_timeout=ACT)
        if check.verdict != "PASS":
            return await self._refuse(g, h, url, "check-failed", check,
                                      "check.py " + g.gate + " " + check.verdict)
        if g.verdict != "approve":
            return await self._refuse(g, h, url, "decider-refused", check, g.reasons)

        dropped: list[str] = []
        h2 = h
        if mode == "fresh":
            drop: GateDropOutput = await workflow.execute_activity(gate_drop, GateDropInput(
                g.branch, h, check.drop,
                f"sign-gate({g.gate}): drop walk-time papers for {g.initiative}\n\n"
                f"Drop, then sign (rule 12). Facts read at {h}."), start_to_close_timeout=ACT)
            h2, dropped = drop.head_after, drop.dropped_files
            moved: DiffOutput = await workflow.execute_activity(
                desk_diff, DiffInput(g.initiative, h, h2, gated), start_to_close_timeout=ACT)
            if sorted(moved.changed) != sorted(dropped):
                return await self._refuse(g, h2, url, "drop-mismatch", check,
                                          f"H' changed {moved.changed}, not only the drop")
            recheck: CheckOutput = await workflow.execute_activity(
                run_check, CheckInput(g.gate, g.initiative, h), start_to_close_timeout=ACT)
            if recheck.verdict != "PASS":
                return await self._refuse(g, h2, url, "recheck-failed", recheck,
                                          "check.py --ref facts-head did not pass")
            blobs = moved.gated_blobs_head
            facts_head = h
        else:
            assert g.previous is not None
            blobs, facts_head = g.previous.gated_blobs, g.previous.facts_head

        yaml = await workflow.execute_activity(attest, AttestInput(
            g.gate, g.initiative, g.pr, facts_head, DECIDER_MODEL), start_to_close_timeout=ACT)
        risks = "\n".join(f"> {r}" for r in check.accepted_risks) or "> none"
        comment = (
            f"**{g.gate} gate, visit {g.visit}: approved** by the intent-decider "
            f"(Paperclip agent `{g.decider_agent}`), signed by Mandate as the gate App.\n\n"
            f"Decider's reasons:\n\n{g.reasons}\n\nAccepted risks shown to the decider "
            f"(signing accepts them):\n\n{risks}\n\n"
            f"Facts: `check.py {g.gate} {g.initiative} --ref {facts_head[:7]}` PASS "
            f"({mode}). Signed head `{h2[:7]}`. Gate workflow: {url}")
        pub: GatePublishOutput = await workflow.execute_activity(gate_publish, GatePublishInput(
            g.pr, h2, True, f"```yaml\n{yaml}\n```", comment,
            [f"{g.gate}/approved"], [f"{g.gate}/revised", f"{g.gate}/stale"]),
            start_to_close_timeout=ACT)
        await workflow.execute_activity(gate_status, GateStatusInput(
            h2, "success",
            f"{g.gate} approved (visit {g.visit}); check.py PASS at facts-head {facts_head[:7]}", url),
            start_to_close_timeout=ACT)
        return result("approved", "", h2, facts_head, check, dropped=dropped,
                      review_url=pub.review_url, comment_url=pub.comment_url,
                      status_state="success", labels=pub.labels, attestation=yaml, gated_blobs=blobs)

    async def _refuse(self, g: GateInput, head: str, url: str, refusal: str,
                      check: CheckOutput | None, why: str) -> GateResult:
        findings = "\n".join(f"- `{f['code']}`: {f['message']}" for f in (check.findings if check else []))
        comment = (f"**{g.gate} gate, visit {g.visit}: refused** ({refusal}).\n\n{why}\n\n"
                   f"{findings}\n\nGate workflow: {url}")
        pub: GatePublishOutput = await workflow.execute_activity(gate_publish, GatePublishInput(
            g.pr, head, False, "", comment, [f"{g.gate}/revised"], [f"{g.gate}/approved"]),
            start_to_close_timeout=ACT)
        await workflow.execute_activity(gate_status, GateStatusInput(
            head, "failure", f"{g.gate} refused (visit {g.visit}): {refusal}", url),
            start_to_close_timeout=ACT)
        return GateResult("refused", refusal, g.initiative, g.gate, g.visit,
                          workflow.info().workflow_id, head, "",
                          check.findings if check else [], check.accepted_risks if check else [],
                          [], "", pub.comment_url, "failure", pub.labels, "", {})


@workflow.defn
class InitiativeWorkflow:
    @workflow.init
    def __init__(self, initiative: str) -> None:
        self._initiative = initiative
        self._handoffs: list[dict[str, object]] = []
        self._forge_queue: list[str] = []
        self._forge: list[dict[str, object]] = []
        self._gates: list[dict[str, object]] = []
        self._last: Attestation | None = None
        self._pr = PR_FOR.get(initiative, 0)
        self._branch_started = initiative in PR_FOR
        self._actions: list[dict[str, object]] = []
        self._closed = False

    @workflow.run
    async def run(self, initiative: str) -> list[dict[str, object]]:
        while True:
            await workflow.wait_condition(lambda: self._closed or bool(self._forge_queue))
            if self._closed and not self._forge_queue:
                return self._handoffs
            step = self._forge_queue.pop(0)
            steps = step.removeprefix("catchup:").split("+")
            allowed = [p.replace("{id}", self._initiative) for s in steps for p in FORGE_STEPS[s]]
            note = (f"Committed by Mandate's forge after an accepted handoff (workflow "
                    f"{workflow.info().workflow_id}).")
            if step.startswith("catchup:"):
                note = (f"Catch-up commit by Mandate's forge for accepted handoffs whose commits "
                        f"were refused by a Mandate parsing bug (EVIDENCE finding 9); steps "
                        f"{', '.join(steps)} (workflow {workflow.info().workflow_id}).")
            out: ForgeCommitOutput = await workflow.execute_activity(forge_commit, ForgeCommitInput(
                self._initiative, step, branch_for(self._initiative), allowed,
                f"{step}: {self._initiative}\n\n{note}"), start_to_close_timeout=ACT)
            self._forge.append({"step": step, "at": workflow.now().isoformat(), **out.__dict__})

    @workflow.update
    def forge_catchup(self, steps: str) -> dict[str, object]:
        """Queue one forge commit covering several accepted steps (recovery, finding 9)."""
        for s in steps.split("+"):
            if s not in FORGE_STEPS:
                return {"status": "refused", "refusal": f"unknown-step: {s}"}
        self._forge_queue.append(f"catchup:{steps}")
        return {"status": "queued", "steps": steps}

    @workflow.signal
    def close(self) -> None:
        self._closed = True

    @workflow.query
    def handoffs(self) -> list[dict[str, object]]:
        return self._handoffs

    @workflow.query
    def forge(self) -> list[dict[str, object]]:
        return self._forge

    @workflow.query
    def gates(self) -> list[dict[str, object]]:
        return self._gates

    @workflow.update
    async def handoff(self, req: HandoffRequest) -> HandoffResult:
        now = workflow.now().isoformat()
        if req.initiative != self._initiative:
            return self._record(req, HandoffResult(
                "refused", "wrong-initiative", req.initiative, req.step,
                [{"code": "wrong-initiative", "message": f"this workflow is {self._initiative}"}],
                [], "", 0, now, "none"))
        check: CheckOutput = await workflow.execute_activity(
            run_check, CheckInput(req.step, req.initiative), start_to_close_timeout=ACT)
        if check.verdict == "USAGE":
            r = HandoffResult("refused", "unknown-step", req.initiative, req.step,
                              [{"code": "unknown-step", "message": check.usage_error}], [], "",
                              check.duration_ms, now, "none")
        elif check.verdict != "PASS":
            r = HandoffResult("refused", "check-failed", req.initiative, req.step, check.findings,
                              check.next_lines, check.handoff_path, check.duration_ms, now, "none")
        elif req.handoff_path.lstrip("./") != check.handoff_path:
            r = HandoffResult("refused", "handoff-path-mismatch", req.initiative, req.step,
                              [{"code": "handoff-path-mismatch",
                                "message": f"the manifest handoff on the desk is {check.handoff_path}"}],
                              check.next_lines, check.handoff_path, check.duration_ms, now, "none")
        else:
            queued = req.step in FORGE_STEPS and self._branch_started
            if queued:
                self._forge_queue.append(req.step)
            r = HandoffResult("accepted", "", req.initiative, req.step, check.findings,
                              check.next_lines, check.handoff_path, check.duration_ms, now,
                              "queued" if queued else "none")
        return self._record(req, r)

    @workflow.update
    async def sign_gate(self, req: SignGateRequest) -> GateResult:
        visit = len(self._gates) + 1
        decider = GATE_DECIDER_AGENT.get(req.gate, "")
        caller = req.caller.get("x-paperclip-agent-id", "")
        wid = f"gate-{req.initiative}-{req.gate}-{visit}"
        refusal = ""
        if req.initiative != self._initiative or not self._pr:
            refusal = "wrong-initiative"
        elif not decider:
            refusal = "unknown-gate"
        elif caller != decider:
            refusal = "not-the-decider"
        elif req.verdict not in ("approve", "refuse"):
            refusal = "bad-verdict"
        elif self._forge_queue:
            refusal = "forge-pending"
        if refusal:
            res = GateResult("refused", refusal, req.initiative, req.gate, visit, "", "", "", [],
                             [], [], "", "", "", [], "", {})
            self._gates.append({"request": req.__dict__, "result": res.__dict__})
            return res
        res = await workflow.execute_child_workflow(GateWorkflow.run, GateInput(
            req.initiative, req.gate, visit, self._pr, branch_for(req.initiative),
            req.verdict, req.reasons, caller, self._last), id=wid)
        if res.status == "approved":
            self._last = Attestation(res.head, res.facts_head, res.gated_blobs)
        self._gates.append({"request": req.__dict__, "result": res.__dict__})
        return res

    @workflow.update
    async def start_branch(self) -> dict[str, object]:
        """Mandate's forge opens the initiative's branch from develop before its first step."""
        if self._branch_started:
            return {"status": "refused", "refusal": "branch-exists"}
        sha = await workflow.execute_activity(forge_start_branch, StartBranchInput(
            branch_for(self._initiative), BASE_BRANCH), start_to_close_timeout=ACT)
        self._branch_started = True
        row: dict[str, object] = {"action": "start-branch", "at": workflow.now().isoformat(),
                                  "branch": branch_for(self._initiative), "base_sha": sha}
        self._actions.append(row)
        return row

    @workflow.update
    async def open_pr(self, title: str, body_path: str, authorized_by: str) -> dict[str, object]:
        """prd-pr-action, `authorization: explicit`: opened only with the authoriser named."""
        if self._pr:
            return {"status": "refused", "refusal": "pr-exists", "pr": self._pr}
        if self._forge_queue:
            return {"status": "refused", "refusal": "forge-pending"}
        if not authorized_by:
            return {"status": "refused", "refusal": "authorization-missing"}
        out: OpenPrOutput = await workflow.execute_activity(forge_open_pr, OpenPrInput(
            branch_for(self._initiative), BASE_BRANCH, title, body_path, authorized_by),
            start_to_close_timeout=ACT)
        self._pr = out.number
        row: dict[str, object] = {"action": "open-pr", "at": workflow.now().isoformat(),
                                  "authorized_by": authorized_by, **out.__dict__}
        self._actions.append(row)
        return row

    @workflow.query
    def actions(self) -> list[dict[str, object]]:
        return self._actions

    @workflow.update
    def override_cap(self, req: OverrideRequest) -> OverrideResult:
        """Kept from PoC 6a: a cap override counts only with a person's approval id (fail closed)."""
        now = workflow.now().isoformat()
        if req.initiative != self._initiative:
            return OverrideResult("refused", "wrong-initiative", req.initiative, req.step, "", now)
        if not req.approved_action_request_id:
            return OverrideResult("refused", "approval-missing", req.initiative, req.step, "", now)
        return OverrideResult("override_recorded", "", req.initiative, req.step,
                              req.approved_action_request_id, now)

    @workflow.update
    async def staged_push(self, req: StagedPushRequest) -> dict[str, object]:
        """Staged against sign-gate rule 12, for the dismissal demo only (recorded in EVIDENCE.md)."""
        out: ForgeCommitOutput = await workflow.execute_activity(forge_staged_push, StagedPushInput(
            branch_for(self._initiative), req.path, req.line,
            f"chore(sandbox): {req.reason}\n\nStaged push after the gate approval, against "
            "sign-gate rule 12, to show the stale-review dismissal."), start_to_close_timeout=ACT)
        url = f"{TEMPORAL_UI}/{workflow.info().workflow_id}"
        await workflow.execute_activity(gate_status, GateStatusInput(
            out.commit_sha, "pending", "head moved after the approval: re-review needed", url),
            start_to_close_timeout=ACT)
        reviews: ReviewsOutput = await workflow.execute_activity(
            pr_reviews, self._pr, start_to_close_timeout=ACT)
        row = {"push": out.__dict__, "reviews_after": [r.__dict__ for r in reviews.reviews]}
        self._forge.append({"step": "staged-push", "at": workflow.now().isoformat(), **row})
        return row

    def _record(self, req: HandoffRequest, result: HandoffResult) -> HandoffResult:
        self._handoffs.append({"request": req.__dict__, "result": result.__dict__})
        return result
