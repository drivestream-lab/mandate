"""Black box (INT-01, INT-02, HND-05, RTE-02): a brief sent through the operator ingress becomes a
PRD pull request opened by Mandate's forge App, worked by the real role agents on Haiku: the
outline, write-prd, the readiness rounds and the promotion, the owner's authorisation, with the
agents asking and answering each other through `ask`, and every issue under the initiative's
tree. The lane then waits at the blocking prd gate (G5). The test stops the initiative at the
end, which cancels the tree; the pull request and the branch stay for a person to read.

Judged only by what the ingress and Paperclip show: the workflow's position, the ledger, and the
issue tree. Agent runs: many, all on Haiku; runs only with MANDATE_ALLOW_AGENT_RUNS=yes.
"""

import time
import uuid

import httpx
import pytest
from pydantic import JsonValue

from tests._helpers.agent_runs import agent_run
from tests._helpers.ingress import ingress_url, operator_headers
from tests._helpers.paperclip_reads import company_id, paperclip_client, read

_WALK_SECONDS = 90 * 60
_POLL_SECONDS = 20
_CLOSE_SECONDS = 120
_ENDED = {"cancelled", "done"}
_PM_NODES = {"write-outline", "write-prd", "run-readiness", "prd-pr-action"}


def _object(value: JsonValue) -> dict[str, JsonValue]:
    assert isinstance(value, dict), value
    return value


def _list(value: JsonValue) -> list[JsonValue]:
    assert isinstance(value, list), value
    return value


def _brief(tag: str) -> dict[str, str]:
    return {
        "title": f"Name the route in 404 answers ({tag})",
        "brief": (
            f"Verify walk {tag}. Testers of the sandbox service lose time on 404 answers: the "
            "answer does not say which method and path were not found. Make every 404 answer "
            "name the method and the path that were asked for, inside the existing error "
            "envelope. A change to error text only: no new endpoint, no data change, no auth "
            "change. Success: a tester reads the method and path in every 404 within one "
            "release. Kill it if testers still report lost time on 404s after that release."
        ),
        "operator": "mandate-verify",
        "reason": "G4 verify: brief to PRD pull request",
    }


def _ledger_types(position: dict[str, JsonValue]) -> list[str]:
    return [str(_object(e)["entry_type"]) for e in _list(position["ledger"])]


@agent_run
@pytest.mark.req("INT-01")
@pytest.mark.req("INT-02")
@pytest.mark.req("HND-05")
@pytest.mark.req("RTE-02")
def test_a_brief_becomes_a_prd_pull_request_by_the_forge_app() -> None:
    tag = uuid.uuid4().hex[:8]
    why = {"operator": "mandate-verify", "reason": "G4 verify cleanup"}
    with (
        httpx.Client(base_url=ingress_url(), headers=operator_headers(), timeout=60) as client,
        paperclip_client() as board,
    ):
        started = client.post("/api/v1/initiatives", json=_brief(tag))
        assert started.status_code == 200, started.text
        initiative = str(_object(started.json()["workflow"])["initiative"])
        root_id = ""
        try:
            deadline = time.monotonic() + _WALK_SECONDS
            position: dict[str, JsonValue] = {}
            while time.monotonic() < deadline:
                position = _object(client.get(f"/api/v1/initiatives/{initiative}/position").json())
                workflow = _object(position["workflow"])
                if workflow.get("tree") is not None:
                    root_id = str(_object(_object(workflow["tree"])["root"])["issue_id"])
                if workflow.get("held") is not None or workflow["state"] == "stopped":
                    break
                time.sleep(_POLL_SECONDS)
            workflow = _object(position["workflow"])
            kinds = _ledger_types(position)
            assert "pull-request-opened" in kinds, f"no pull request; held: {workflow.get('held')}"
            assert workflow.get("held") == "the blocking gate prd decides next"

            steps = [_object(s) for s in _list(workflow["steps"])]
            nodes = [str(s["node"]) for s in steps]
            assert nodes[0] == "write-outline" and nodes[-1] == "prd-pr-action"
            assert {"write-prd", "run-readiness"} <= set(nodes) <= _PM_NODES
            ledger = [_object(e) for e in _list(position["ledger"])]
            opened = next(e for e in ledger if e["entry_type"] == "pull-request-opened")
            payload = _object(opened["payload"])
            assert opened["actor"] == "forge-app" and str(payload["url"]).startswith("https://")
            authorised = [
                e
                for e in ledger
                if e["entry_type"] == "authorisation"
                and _object(e["payload"])["decision"] == "authorise"
            ]
            assert authorised and authorised[-1]["authoriser"] == opened["authoriser"]
            pm_step = next(s for s in steps if s["node"] == "prd-pr-action")
            assert opened["authoriser"] == pm_step["agent_id"], "the authoriser through the gateway"
            commits = [e for e in ledger if e["entry_type"] == "forge-commit"]
            assert len(commits) >= 3, "outline, prd and readiness each committed by the forge"
            acts = [e for e in ledger if e["entry_type"] != "operator-trigger"]
            assert {str(_object(e["payload"]).get("root_issue_id")) for e in acts} == {root_id}

            tree_issues = [
                _object(i)
                for i in _list(
                    read(board, f"/companies/{company_id()}/issues?descendantOf={root_id}")
                )
            ]
            tree_ids = {str(i["id"]) for i in tree_issues}
            assert {str(s["issue_id"]) for s in steps} <= tree_ids, "every step under the tree"
            asked = [e for e in ledger if e["entry_type"] == "question-asked"]
            assert asked, "the agents asked each other through ask"
            assert {str(_object(e["payload"])["question_issue"]) for e in asked} <= tree_ids
            for step in steps:
                issue = _object(read(board, f"/issues/{step['issue_id']}"))
                assert issue["status"] == "done", f"{step['identifier']} is {issue['status']}"
        finally:
            client.post(f"/api/v1/initiatives/{initiative}/stop", json=why)
            if root_id:
                deadline = time.monotonic() + _CLOSE_SECONDS
                open_left = ["unchecked"]
                while open_left and time.monotonic() < deadline:
                    listed = _list(
                        read(board, f"/companies/{company_id()}/issues?descendantOf={root_id}")
                    )
                    open_left = [
                        str(_object(i)["id"]) for i in listed if _object(i)["status"] not in _ENDED
                    ]
                    if open_left:
                        time.sleep(5)
                assert not open_left, f"stop left issues open under {root_id}: {open_left}"
