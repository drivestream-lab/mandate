"""Black box (HIR-06): the programme is hired through the operator ingress and becomes ready.
Judged by the API (the workflow's readiness and its ledger), and by Paperclip: one agent per
persona of the pin's hiring manifest, none with the right to assign tasks, and each agent's
effective tools exactly its role's on Mandate's two connections. The hire's model checks may wake
agents the first time, so it runs only with agent runs allowed."""

import os
import time
from pathlib import Path

import httpx
import pytest
import yaml
from pydantic import JsonValue, TypeAdapter

from tests._helpers.agent_runs import agent_run
from tests._helpers.ingress import ingress_url, operator_headers
from tests._helpers.paperclip_reads import company_id, paperclip_client, read

_MANIFEST = Path("config/pins/v3.0.0-rc.7/hiring.yaml")
_TIMEOUT_SECONDS = 900
_DONE = ("ready", "not-ready")

Json = dict[str, JsonValue]
_JSON: TypeAdapter[Json] = TypeAdapter(Json)
_JSON_LIST: TypeAdapter[list[Json]] = TypeAdapter(list[Json])


def _personas() -> dict[str, Json]:
    manifest = _JSON.validate_python(yaml.safe_load(_MANIFEST.read_text(encoding="utf-8")))
    return TypeAdapter(dict[str, Json]).validate_python(manifest["personas"])


def _hire(client: httpx.Client, programme: str) -> Json:
    before = _JSON.validate_python(client.get(f"/api/v1/programmes/{programme}/readiness").json())
    hires = _JSON.validate_python(before["workflow"])["hires"]
    assert isinstance(hires, int)
    body = {"operator": "mandate-verify", "reason": "G3 verify scenario: hire the programme"}
    response = client.post(f"/api/v1/programmes/{programme}/hire", json=body)
    assert response.status_code == 200, response.text
    deadline = time.monotonic() + _TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        view = _JSON.validate_python(client.get(f"/api/v1/programmes/{programme}/readiness").json())
        workflow = _JSON.validate_python(view["workflow"])
        count = workflow["hires"]
        assert isinstance(count, int)
        if count > hires and workflow["state"] in _DONE:
            return view
        time.sleep(5)
    raise AssertionError(f"the hire did not end within {_TIMEOUT_SECONDS} s")


def _expected_tools(spec: Json) -> tuple[set[str], bool]:
    tools = _JSON.validate_python(spec.get("tools") or {})
    mandate = TypeAdapter(list[str]).validate_python(tools.get("mandate") or [])
    return set(mandate), tools.get("github_reads") is True


@agent_run
@pytest.mark.req("HIR-06")
def test_the_programme_is_hired_and_ready_through_the_ingress() -> None:
    programme = os.environ["PROGRAMME_NAME"]
    label = os.environ["MCP_CONNECTION_LABEL"]
    with httpx.Client(base_url=ingress_url(), headers=operator_headers(), timeout=60) as client:
        view = _hire(client, programme)
    workflow = _JSON.validate_python(view["workflow"])
    steps = _JSON_LIST.validate_python(workflow["steps"])
    assert workflow["state"] == "ready", steps
    assert [s["step"] for s in steps] == ["agents", "tool-access", "profiles", "models", "apps"]
    assert all(s["passed"] is True for s in steps)
    ledger = [e["entry_type"] for e in _JSON_LIST.validate_python(view["ledger"])]
    assert ledger[-1] == "readiness-recorded"
    assert "programme-trigger" in ledger and "agent-hired" in ledger

    personas = _personas()
    company = company_id()
    with paperclip_client() as paperclip:
        agents = {
            str(a["name"]): a
            for a in _JSON_LIST.validate_python(read(paperclip, f"/companies/{company}/agents"))
            if a.get("status") != "terminated"
        }
        connections = _JSON_LIST.validate_python(
            _JSON.validate_python(read(paperclip, f"/companies/{company}/tools/connections"))[
                "connections"
            ]
        )
        live = {str(c["name"]): str(c["id"]) for c in connections if c["status"] != "archived"}
        mandate_id = live[f"Mandate ({label})"]
        github_id = live[f"Mandate GitHub read-only ({label})"]
        catalog = _JSON_LIST.validate_python(
            _JSON.validate_python(read(paperclip, f"/tool-connections/{github_id}/catalog"))[
                "catalog"
            ]
        )
        reads = {
            str(e["toolName"])
            for e in catalog
            if e["status"] == "active" and not e["isWrite"] and not e["isDestructive"]
        }
        for persona, spec in personas.items():
            agent = agents[f"{programme} {persona}"]
            permissions = _JSON.validate_python(agent["permissions"])
            assert permissions.get("canAssignTasks") is not True, persona
            effective = _JSON.validate_python(
                read(
                    paperclip, f"/companies/{company}/tools/profiles/effective/agents/{agent['id']}"
                )
            )
            allowed = _JSON_LIST.validate_python(effective["allowedTools"])
            mandate, github_reads = _expected_tools(spec)
            assert {
                str(t["toolName"]) for t in allowed if t["connectionId"] == mandate_id
            } == mandate
            on_github = {str(t["toolName"]) for t in allowed if t["connectionId"] == github_id}
            assert on_github == (reads if github_reads else set()), persona
            assert {str(t["connectionId"]) for t in allowed} <= {mandate_id, github_id}, persona
