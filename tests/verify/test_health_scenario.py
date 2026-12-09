"""Black box: the deployed Mandate answers its health read through the ingress, and its database
dependency is up (so the deploy ran against a database at head)."""

import httpx

from tests._helpers.ingress import ingress_url


def test_the_deployed_mandate_is_healthy_through_the_ingress() -> None:
    response = httpx.get(f"{ingress_url()}/health", timeout=10)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "up"
    assert body["dependencies"], "the health read names its dependencies"
    assert set(body["dependencies"].values()) == {"up"}
