"""Black box (INT-01, INT-02, OPS-01, OPS-02, OPS-03): an operator sends a brief through the
ingress only; Mandate opens the initiative's tree in Paperclip (root, an unassigned lane issue with
its facts block, the first step assigned to the persona that holds the skill); the same brief
names the same initiative; pause, resume and stop act on it, and stop cancels the whole tree. A
call without the operator token is refused.

Intake assigns the first step, so Paperclip wakes that agent: the scenario is an agent run.
"""

import time
import uuid

import httpx
import pytest
from pydantic import JsonValue

from tests._helpers.agent_runs import agent_run
from tests._helpers.ingress import ingress_url, operator_headers
from tests._helpers.paperclip_reads import company_id, paperclip_client, read

_OPEN_SECONDS = 240
_CLOSE_SECONDS = 90
_ENDED = {"cancelled", "done"}
_QUIET_SECONDS = 45


@pytest.mark.req("OPS-01")
def test_a_call_without_the_operator_token_is_refused() -> None:
    with httpx.Client(base_url=ingress_url(), timeout=30) as client:
        assert client.get("/api/v1/initiatives/INIT-X/position").status_code == 401
        wrong = {"Authorization": "Bearer wrong"}
        assert client.get("/api/v1/initiatives/INIT-X/position", headers=wrong).status_code == 401
        assert client.post("/api/v1/initiatives", json={}, headers=wrong).status_code == 401
        assert client.get("/health").status_code == 200


def _object(value: JsonValue) -> dict[str, JsonValue]:
    assert isinstance(value, dict), value
    return value


def _issues(board: httpx.Client, query: str) -> list[dict[str, JsonValue]]:
    listed = read(board, f"/companies/{company_id()}/issues?{query}")
    assert isinstance(listed, list)
    return [_object(item) for item in listed]


def _await_step(client: httpx.Client, initiative: str) -> dict[str, JsonValue]:
    deadline = time.monotonic() + _OPEN_SECONDS
    while time.monotonic() < deadline:
        workflow = _object(client.get(f"/api/v1/initiatives/{initiative}/position").json())
        position = _object(workflow["workflow"])
        if position.get("open_step") is not None:
            return position
        time.sleep(3)
    raise AssertionError(f"{initiative} opened no step within {_OPEN_SECONDS} s")


@agent_run
@pytest.mark.req("INT-01")
@pytest.mark.req("INT-02")
@pytest.mark.req("OPS-02")
@pytest.mark.req("OPS-03")
def test_a_brief_becomes_an_initiative_tree_that_the_operator_pauses_and_stops() -> None:
    tag = uuid.uuid4().hex[:8]
    brief = {
        "title": f"verify intake {tag}",
        "brief": f"Verify probe {tag}: a 404 for an unknown route names the method and path.",
        "operator": "mandate-verify",
        "reason": "G4 verify scenario",
    }
    why = {"operator": "mandate-verify", "reason": "G4 verify scenario"}
    with (
        httpx.Client(base_url=ingress_url(), headers=operator_headers(), timeout=60) as client,
        paperclip_client() as board,
    ):
        started = client.post("/api/v1/initiatives", json=brief)
        assert started.status_code == 200, started.text
        initiative = str(_object(started.json()["workflow"])["initiative"])
        assert initiative.startswith("INIT-MANDATE-")
        root_id = ""
        try:
            position = _await_step(client, initiative)
            tree = _object(position["tree"])
            step = _object(position["open_step"])
            root_id = str(_object(tree["root"])["issue_id"])
            lane_id = str(_object(tree["lane"])["issue_id"])
            assert step["node"] == "write-outline" and step["persona"] == "product-manager"

            root = _object(read(board, f"/issues/{root_id}"))
            assert initiative in str(root["title"]) and root.get("parentId") is None
            lanes = _issues(board, f"parentId={root_id}")
            assert [lane["id"] for lane in lanes] == [lane_id]
            assert lanes[0].get("assigneeAgentId") is None, "nobody works the lane issue"
            assert "mandate:lane-facts" in str(lanes[0]["description"])
            steps = _issues(board, f"parentId={lane_id}")
            assert [s["id"] for s in steps] == [step["issue_id"]]
            agent = _object(read(board, f"/agents/{steps[0]['assigneeAgentId']}"))
            assert agent["name"] == "mandate-sandbox product-manager"

            again = client.post("/api/v1/initiatives", json=brief)
            assert again.status_code == 200, again.text
            assert _object(again.json()["workflow"])["initiative"] == initiative
            assert _object(_object(_await_step(client, initiative)["tree"])["root"]) == _object(
                tree["root"]
            )

            states: list[str] = []
            for trigger in ("pause", "resume", "stop"):
                response = client.post(f"/api/v1/initiatives/{initiative}/{trigger}", json=why)
                assert response.status_code == 200, response.text
                states.append(str(_object(response.json()["workflow"])["state"]))
            assert states == ["paused", "running", "stopped"]
            refused = client.post(f"/api/v1/initiatives/{initiative}/resume", json=why)
            assert refused.status_code in (404, 409)
            assert client.post(f"/api/v1/initiatives/{initiative}/start", json=why).status_code in (
                404,
                409,
            )
        finally:
            client.post(f"/api/v1/initiatives/{initiative}/stop", json=why)
            if root_id:
                deadline = time.monotonic() + _CLOSE_SECONDS
                open_left = ["unchecked"]
                while open_left and time.monotonic() < deadline:
                    tree_issues = [_object(read(board, f"/issues/{root_id}"))]
                    tree_issues += _issues(board, f"descendantOf={root_id}")
                    open_left = [str(i["id"]) for i in tree_issues if i["status"] not in _ENDED]
                    if open_left:
                        time.sleep(3)
                assert not open_left, f"stop left issues open under {root_id}: {open_left}"
                # A step's watchdog reviews the step as it is cancelled, as a new child of the step
                # after the hold (MAN-835): the stop ends watchdogs first, so none opens later.
                time.sleep(_QUIET_SECONDS)
                later = _issues(board, f"descendantOf={root_id}")
                reopened = [
                    f"{i['identifier']} {i['title']}" for i in later if i["status"] not in _ENDED
                ]
                assert not reopened, f"issues opened under {root_id} after the stop: {reopened}"
        ledger = client.get(f"/api/v1/initiatives/{initiative}/position").json()["ledger"]
        kinds = [entry["entry_type"] for entry in ledger]
        assert "initiative-opened" in kinds and "step-opened" in kinds
        assert "initiative-closed" in kinds
        opened = next(e for e in ledger if e["entry_type"] == "initiative-opened")
        assert opened["payload"]["root_issue_id"] == root_id
        assert {e["actor"] for e in ledger if e["entry_type"] == "operator-trigger"} == {
            "mandate-verify"
        }
