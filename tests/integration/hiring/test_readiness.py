"""Readiness on 3190 (HIR-06): a test-open per persona is a real run on its model; each App is
installed on the programme's repos with its role's permissions; a passed model check is kept in
the ledger and not run again."""

import pytest

from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.hiring_service import HiringService
from src.business_services.hiring.readiness_service import ReadinessService
from tests._helpers.agent_runs import agent_run
from tests._helpers.live_container import live_container


@agent_run
@pytest.mark.req("HIR-06")
async def test_every_persona_opens_on_its_model_and_every_app_can_act() -> None:
    async with live_container() as container:
        loaded = container.get(HiringManifestService).load()
        hired = await container.get(HiringService).hire_agents(loaded)
        agent_ids = {a.persona: a.agent_id for a in hired.agents}
        readiness = container.get(ReadinessService)

        report = await readiness.check(loaded, agent_ids)
        assert report.causes == ()
        assert {c.subject for c in report.models} == {f"model {p}" for p in agent_ids}
        assert {c.subject for c in report.apps} == {"app forge", "app gate", "app read", "app held"}

        again = await readiness.check(loaded, agent_ids)
        assert all("passed before (ledger)" in c.detail for c in again.models)
