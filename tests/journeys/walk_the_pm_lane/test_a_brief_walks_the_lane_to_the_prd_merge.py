"""Journey: a brief walks the PM lane by itself and the prd gate merges into develop.

Real Paperclip, Temporal, Postgres and the sandbox meta repo; scripted agents (ADR-022) play the
product manager (builder and challenger) and the intent-decider, each hired into its role. The forge
is the pool App test-2 and Mandate's own App (mandate-test) signs and merges at L2. The window is 6
seconds. The cycle is the whole one, routed as the pinned workflow says (rc.6): a readiness round
that needs input, one that names a rival, the rival, a readiness that passes and recommends the
promote, write-prd promoting, the pull request and the gate.
"""

import re

import pytest

from src.business_services.gates.gate_item_service import GateItemService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.business_services.lane.pin_service import LanePinService
from src.engine.gates.merge_gate_rules import sign_refusals
from src.models.gate_models import PullRequestRef
from src.models.lane_models import LaneStatusType
from src.models.merge_gate_models import SignCandidate
from tests.journeys.journey_support import AppCredentials
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.walk_the_pm_lane.assembly import make_worker
from tests.journeys.walk_the_pm_lane.conftest import Lane
from tests.journeys.walk_the_pm_lane.support import (
    assert_nothing_twice,
    github_get,
    start,
    until,
)

pytestmark = [pytest.mark.req("REQ-23"), pytest.mark.gate_app_only]


async def test_a_brief_walks_write_outline_to_a_merged_prd(
    lane: Lane, test_app_credentials: AppCredentials, github_app: GitHubAppService
) -> None:
    async with make_worker(lane.client, lane.queue, lane.service):
        item = await start(lane)
        done = await until(
            lane,
            item,
            {LaneStatusType.COMPLETE, LaneStatusType.FAILED, LaneStatusType.WAITING_FOR_HUMAN},
        )
    assert done.status is LaneStatusType.COMPLETE, (done.waiting_reason, done.history)
    trail = [h for h in done.history if " -> " in h]
    visited = [h.split(" -> ")[0] for h in trail]
    assert visited[:4] == ["write-outline", "outline", "write-prd", "run-readiness"], visited
    assert visited.count("run-readiness") >= 3 and visited.count("write-prd") >= 3, visited
    assert visited[-3:] == ["write-prd", "prd-pr-action", "prd"], visited
    assert any(h.startswith("write-prd -> prd-pr-action (promoted)") for h in trail), trail
    assert any(h.startswith("prd -> ground-prd") for h in trail), trail

    token = test_app_credentials.installation_token((META_REPO,))
    pull = github_get(token, f"/repos/drivestream-lab/{META_REPO}/pulls/{done.pr_number}").json()
    assert pull["merged"] is True and pull["base"]["ref"] == "develop" and pull["draft"] is False
    assert pull["user"]["login"].endswith("[bot]") and "test-2" in pull["user"]["login"]
    # Opened with prd/revised (the forge journey proves it); the sign moved it to prd/approved.
    assert [label["name"] for label in pull["labels"]] == ["prd/approved"]
    merged = github_get(
        token,
        f"/repos/drivestream-lab/{META_REPO}/contents/docs/prd/{done.initiative_id}.md?ref=develop",
    )
    assert merged.status_code == 200
    gone = github_get(
        token,
        f"/repos/drivestream-lab/{META_REPO}/contents/docs/readiness/{done.initiative_id}/questions.md?ref=develop",
    )
    assert gone.status_code == 404

    decider = lane.agents[("intent-decider", "decider")]
    decided = await lane.services.decisions_by(decider)
    assert decided >= 8, decided  # every point of the walk, and the gate's merge decision
    kinds = await lane.services.entry_types()
    recorded = [str(e.payload.get("step")) for e in await lane.services.gate_steps()]
    for step in ("evaluated", "drop-committed", "signing", "signed"):
        assert step in recorded, (step, recorded)
    assert recorded.count("signing") == 1 and recorded.count("signed") == 1, recorded
    approves = [
        r
        for r in github_get(
            token, f"/repos/drivestream-lab/{META_REPO}/pulls/{done.pr_number}/reviews"
        ).json()
        if r["state"] == "APPROVED"
        and r["user"]["login"].casefold() == (await github_app.app_login()).casefold()
    ]
    assert len(approves) == 1, approves  # the gate App's one Approve, on the drop commit H'
    assert approves[0]["commit_id"] == pull["head"]["sha"] or pull["merged"]
    assert "gate_step" in kinds
    await assert_nothing_twice(lane, item, done, token)

    # Every issue Mandate filed for the walk tells the agent to follow the SKILL.md, never to run
    # the skill (the pinned skills are user-invocable only).
    filed = [
        i
        for i in await lane.paperclip.list_issues()
        if f"Work item: {item}\n" in (i.description or "") and "\nStep: " in (i.description or "")
    ]
    assert filed
    attached_inputs = 0
    for listed in filed:
        # The issue list returns only the start of a description: each issue is read in full.
        issue = await lane.paperclip.get_issue(listed.id)
        text = issue.description or ""
        assert "run the skill" not in text.lower(), issue.title
        # The agent cannot see the branch: every file the issue lists as an input is attached to
        # it as that issue document, so it was there when the agent was woken.
        listed_inputs = re.findall(r"^- `[^`]+` is the issue document `([^`]+)`", text, re.M)
        if listed_inputs:
            keys = {d.key for d in await lane.paperclip.list_documents(issue.id)}
            assert set(listed_inputs) <= keys, (issue.title, set(listed_inputs) - keys)
            attached_inputs += len(listed_inputs)
        if issue.title.startswith("Decide "):
            assert "run no skill" in text or "do not run it" in text, issue.title
        else:  # a step starts with the slash invocation and keeps the SKILL.md fallback
            assert text.startswith("/") and "SKILL.md" in text, issue.title
    assert attached_inputs > 0  # the walk's steps and decisions were given the item's files

    # The producers REVIEWERS compares the signer with are the agents of the hops, never the
    # decider: a decision issue is not a hop.
    gate_items = GateItemService(
        lane.postgres,
        lane.items,
        LanePinService(GitHubRepositoryAccessService(github_app)),
        lane.services.repository,
    )
    producers = await gate_items.producers(item)
    assert producers == {
        lane.agents[("product-manager", "builder")],
        lane.agents[("product-manager", "judge")],
    }
    assert decider not in producers
    # The sign's own refusal over these producers: the decider is not among the authors, and a
    # decider who is one (the pin's author-is-decider rule) is refused.
    found = await gate_items.for_pull(
        PullRequestRef(repo=META_REPO, number=done.pr_number or 0), done.branch, "develop"
    )
    assert found is not None
    pinned = found.pin.contract
    clear = SignCandidate(is_draft=False, labels=(), authors=frozenset(producers), decider=decider)
    assert sign_refusals(pinned, clear) == ()
    guilty = clear.model_copy(update={"decider": sorted(producers)[0]})
    assert any(r.startswith("author-is-decider") for r in sign_refusals(pinned, guilty))
    assert (await lane.services.ledger.verify()).is_intact
