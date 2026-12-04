"""Journey: from a real onboarding to the lane's first step, on the production path.

The real app starts with its real lifespan and the live configuration (no static Paperclip agent,
no RUNNER_HIRING_HOLDERS); POST /api/v1/programmes enrols the fleet in the run's Paperclip; the
worker's own pieces bind the enrolled Delivery Coordinator and resolve the PM builder through the
production roster; the step service then assigns write-outline to it. Nothing is scripted or
pre-hired: the hire is the one onboarding recorded. The agents have no model login here, so the
step is not run; it stops once the assignment is made."""

import asyncio
import shutil
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from jose import jwt

from src.app import create_app
from src.business_services.fleet.coordinator_binding_service import CoordinatorBindingService
from src.business_services.lane.roster import AgentRoster
from src.business_services.lane.step_service import StepService
from src.business_services.roles.role_service import RefusedError, RoleService
from src.configs.base_settings import BaseSettings
from src.di.dependency_container import provide_service, reset_container
from src.infra_services.github_forge_service import GitHubForgeService
from src.infra_services.paperclip_service import PaperclipService
from src.models.assignment_watch_models import AssignmentWatchWiring
from src.models.lane_models import StepEndType
from src.models.role_models import AgentAction
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.journey_support import forge_secrets_folder, signer_secrets_folder

pytestmark = pytest.mark.req("REQ-23")


def _env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, identity: MandateIdentity, key: Path
) -> str:
    signer, forge = signer_secrets_folder(Path.home()), forge_secrets_folder(Path.home())
    secret = "journey-secret-" + uuid.uuid4().hex
    for prefix, folder in (("GITHUB_APP", signer), ("GITHUB_FORGE", forge)):
        monkeypatch.setenv(f"{prefix}_APP_ID_FILE", str(folder / "github-app-id"))
        monkeypatch.setenv(
            f"{prefix}_INSTALLATION_ID_FILE", str(folder / "github-app-installation-id")
        )
        monkeypatch.setenv(f"{prefix}_PRIVATE_KEY_FILE", str(sorted(folder.glob("*.pem"))[0]))
    for name, value in {
        "FLEET_PAPERCLIP_BASE_URL": identity.base_url,
        "FLEET_PROVISIONER_KEY_FILE": str(key),
        "FLEET_COORDINATOR_KEYS_DIR": str(tmp_path / "coordinators"),
        "FLEET_CATALOGUE_COMMIT": "a" * 40,
        "JWT_ALGORITHM": "HS256",
        "JWT_SECRET_KEY": secret,
        "FLEET_REQUIRE_SHARED_CLAUDE_ACCOUNT": "false",
        "LANE_STEP_TIMEOUT_SECONDS": "4",
        "LANE_POLL_SECONDS": "1",
    }.items():
        monkeypatch.setenv(name, value)
    for name in (
        "PAPERCLIP_BASE_URL",
        "PAPERCLIP_COMPANY_ID",
        "PAPERCLIP_AGENT_ID",
        "PAPERCLIP_TOKEN_FILE",
        "RUNNER_HIRING_HOLDERS",
    ):
        monkeypatch.delenv(name, raising=False)
    BaseSettings.clear_instances()
    return jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "role": "admin",
            "iss": "mandate",
            "aud": "drivestream",
            "exp": datetime.now(UTC) + timedelta(minutes=30),
        },
        secret,
        algorithm="HS256",
    )


async def test_agents_enrolled_by_onboarding_pass_the_role_check_and_get_the_first_step(
    mandate_identity: MandateIdentity,
    provisioner_key_file: Path,
    database: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = tmp_path / "provisioner.key"
    shutil.copy(provisioner_key_file, key)
    token = _env(monkeypatch, tmp_path, mandate_identity, key)
    reset_container()
    app = create_app()
    try:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://mandate") as http:
                headers = {"Authorization": f"Bearer {token}"}
                posted = await http.post(
                    "/api/v1/programmes",
                    json={
                        "meta_repo": META_REPO,
                        "paperclip_company_id": mandate_identity.company_id,
                    },
                    headers=headers,
                )
                assert posted.status_code == 202, posted.text
                programme = posted.json()["programme"]
                deadline = time.monotonic() + 420
                state = ""
                while time.monotonic() < deadline:
                    state = (
                        await http.get(f"/api/v1/programmes/{programme}", headers=headers)
                    ).json()["state"]
                    if state in ("ready", "failed", "waiting_for_human"):
                        break
                    await asyncio.sleep(3)
                assert state == "ready", state

            # The worker's own pieces, built by the production container with the live settings.
            await provide_service(GitHubForgeService).initialize()
            assert await provide_service(CoordinatorBindingService).bind_once()
            paperclip = provide_service(PaperclipService)
            assert paperclip.is_initialised
            builder = await provide_service(AgentRoster).agent_id(
                programme, "product-manager", "builder"
            )
            decider = await provide_service(AgentRoster).agent_id(
                programme, "intent-decider", "decider"
            )

            # The hire onboarding recorded is the one the role check reads, with no configured
            # holders: right role and programme passes; any other role or programme is refused.
            wiring = provide_service(AssignmentWatchWiring)
            assert wiring.holders == frozenset()
            roles = provide_service(RoleService)
            await roles.require_in_role(
                AgentAction(
                    agent_id=builder, programme=programme, role="product-manager", activity="x"
                ),
                wiring.holders,
                wiring.stamp,
            )
            for role, other_programme in (
                ("intent-decider", programme),
                ("product-manager", "another"),
            ):
                with pytest.raises(RefusedError):
                    await roles.require_in_role(
                        AgentAction(
                            agent_id=builder, programme=other_programme, role=role, activity="x"
                        ),
                        wiring.holders,
                        wiring.stamp,
                    )
            with pytest.raises(RefusedError):
                await roles.require_in_role(
                    AgentAction(
                        agent_id=str(uuid.uuid4()),
                        programme=programme,
                        role="product-manager",
                        activity="x",
                    ),
                    wiring.holders,
                    wiring.stamp,
                )

            # The lane's first step goes to the enrolled builder, through the production step
            # service. The agent has no model login here, so the step window passes unanswered.
            result = await provide_service(StepService).run(
                str(uuid.uuid4()), programme, "product-manager", builder, "write-outline", 1,
                "write-outline", "Carry out the pinned skill `write-outline`", [],
            )  # fmt: skip
            # No login: the run either fails at once or never ends; either way the step was
            # assigned to the enrolled builder, which is what is proved here.
            assert result.end in (StepEndType.STALLED, StepEndType.RUN_FAILED)
            assert result.agent_id == builder
            issue = await paperclip.get_issue(result.issue_id)
            assert issue.assignee_agent_id == builder and decider != builder
    finally:
        reset_container()
        BaseSettings.clear_instances()
