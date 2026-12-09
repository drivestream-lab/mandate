"""Black box (OPS-01, OPS-02, OPS-03): an operator drives an initiative through the ingress only,
start, pause, resume and stop, reads its position from the workflow and the ledger, and a call
without the operator token is refused."""

import uuid

import httpx
import pytest

from tests._helpers.ingress import ingress_url, operator_headers


@pytest.mark.req("OPS-01")
def test_a_call_without_the_operator_token_is_refused() -> None:
    with httpx.Client(base_url=ingress_url(), timeout=30) as client:
        assert client.get("/api/v1/initiatives/INIT-X/position").status_code == 401
        wrong = {"Authorization": "Bearer wrong"}
        assert client.get("/api/v1/initiatives/INIT-X/position", headers=wrong).status_code == 401
        assert client.get("/health").status_code == 200


@pytest.mark.req("OPS-02")
@pytest.mark.req("OPS-03")
def test_an_initiative_is_started_paused_resumed_and_stopped_through_the_ingress() -> None:
    initiative = f"INIT-VERIFY-{uuid.uuid4().hex[:6].upper()}"
    body = {"operator": "mandate-verify", "reason": "G2 verify scenario"}
    with httpx.Client(base_url=ingress_url(), headers=operator_headers(), timeout=60) as client:
        assert client.get(f"/api/v1/initiatives/{initiative}/position").status_code == 404
        states: list[str] = []
        for trigger in ("start", "pause", "resume", "stop"):
            response = client.post(f"/api/v1/initiatives/{initiative}/{trigger}", json=body)
            assert response.status_code == 200, response.text
            states.append(response.json()["workflow"]["state"])
        assert states == ["running", "paused", "running", "stopped"]
        refused = client.post(f"/api/v1/initiatives/{initiative}/resume", json=body)
        assert refused.status_code in (404, 409)
        position = client.get(f"/api/v1/initiatives/{initiative}/position")
        if position.status_code == 200:
            ledger = position.json()["ledger"]
            assert [entry["entry_type"] for entry in ledger] == ["operator-trigger"] * 4
            assert {entry["actor"] for entry in ledger} == {"mandate-verify"}
