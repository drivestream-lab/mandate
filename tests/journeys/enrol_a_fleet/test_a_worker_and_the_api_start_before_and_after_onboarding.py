"""Journeys: the start-up of the live fleet's two processes, on the run's real stack.

A worker with no static agent waits for a Delivery Coordinator and takes it once onboarding has
stored its key (and does not crash while it waits). The API, started with its real lifespan,
opens the clients its routes use, so POST /api/v1/programmes gets past reading the meta repo."""

import shutil
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import text

from src.business_services.fleet.coordinator_binding_service import CoordinatorBindingService
from src.configs.base_settings import BaseSettings
from src.configs.fleet_settings import FleetSettings
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.infra_services.paperclip_service import PaperclipNotBoundError, PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.fleet_models import ProgrammeRecord
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.journey_support import (
    AppCredentials,
    StackAddresses,
    signer_secrets_folder,
)

pytestmark = pytest.mark.req("REQ-23")


async def test_a_worker_with_no_static_agent_waits_then_binds_the_enrolled_coordinator(
    postgres: PostgresService,
    mandate_identity: MandateIdentity,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key_file = tmp_path / "coordinator.key"
    shutil.copy(mandate_identity.token_file, key_file)
    key_file.chmod(0o600)
    fleet_settings = FleetSettings(
        paperclip_base_url=mandate_identity.base_url,
        provisioner_key_file=key_file,
        coordinator_keys_dir=tmp_path / "coordinators",
        catalogue_commit="a" * 40,
    )
    paperclip = PaperclipService(deferred=True)
    fleet = FleetRepository()
    binding = CoordinatorBindingService(paperclip, postgres, fleet, fleet_settings)

    # No onboarding yet: the client waits and says so; calls that need an identity raise.
    await paperclip.initialize()
    assert not await binding.bind_once()
    assert not paperclip.is_bound
    with pytest.raises(PaperclipNotBoundError):
        await paperclip.list_labels()

    # Onboarding stores a Coordinator and its key: the next look binds and opens the client.
    name = f"waits-{uuid.uuid4().hex[:6]}"
    async with postgres.transaction() as session:
        await fleet.save_programme(
            session,
            ProgrammeRecord(
                programme=name,
                company_id=mandate_identity.company_id,
                meta_repo="mandate-sandbox-meta",
            ),
        )
    async with postgres.get_session() as session:
        assert await fleet.coordinated_programmes(session) == []
    assert not await binding.bind_once()  # enrolled, but no Coordinator stored yet
    async with postgres.transaction() as session:
        await fleet.set_coordinator(session, name, mandate_identity.agent_id, str(key_file))
    assert await binding.bind_once()
    assert paperclip.is_bound and paperclip.is_initialised
    assert paperclip.agent_id == mandate_identity.agent_id
    assert await paperclip.health_check()
    await paperclip.close()


async def test_a_bind_that_fails_leaves_no_identity_and_the_next_poll_binds(
    postgres: PostgresService, mandate_identity: MandateIdentity, tmp_path: Path
) -> None:
    key_file = tmp_path / "coordinator.key"
    shutil.copy(mandate_identity.token_file, key_file)
    key_file.chmod(0o600)
    name = f"retries-{uuid.uuid4().hex[:6]}"
    fleet = FleetRepository()
    async with postgres.transaction() as session:
        await fleet.save_programme(
            session,
            ProgrammeRecord(
                programme=name,
                company_id=mandate_identity.company_id,
                meta_repo="mandate-sandbox-meta",
            ),
        )
        await fleet.set_coordinator(session, name, mandate_identity.agent_id, str(key_file))
    paperclip = PaperclipService(deferred=True)

    def fleet_at(base_url: str) -> FleetSettings:
        return FleetSettings(
            paperclip_base_url=base_url,
            provisioner_key_file=key_file,
            coordinator_keys_dir=tmp_path / "coordinators",
            catalogue_commit="a" * 40,
        )

    # Paperclip is unreachable the first time: the bind raises and leaves nothing behind.
    unreachable = CoordinatorBindingService(
        paperclip, postgres, fleet, fleet_at("http://127.0.0.1:9")
    )
    with pytest.raises(Exception, match="."):
        await unreachable.bind_once()
    assert not paperclip.is_bound and not paperclip.is_initialised

    # A later poll, with Paperclip back, binds and opens the client.
    reachable = CoordinatorBindingService(
        paperclip, postgres, fleet, fleet_at(mandate_identity.base_url)
    )
    assert await reachable.bind_once()
    assert paperclip.is_bound and paperclip.is_initialised
    await paperclip.close()


def _api_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, identity: MandateIdentity, key_present: bool
) -> str:
    signer = signer_secrets_folder(Path.home())
    key_file = tmp_path / "provisioner.key"
    if key_present:
        shutil.copy(identity.token_file, key_file)
    secret = "journey-secret-" + uuid.uuid4().hex
    for name, value in {
        "GITHUB_APP_APP_ID_FILE": str(signer / "github-app-id"),
        "GITHUB_APP_INSTALLATION_ID_FILE": str(signer / "github-app-installation-id"),
        "GITHUB_APP_PRIVATE_KEY_FILE": str(sorted(signer.glob("*.pem"))[0]),
        "FLEET_PAPERCLIP_BASE_URL": identity.base_url,
        "FLEET_PROVISIONER_KEY_FILE": str(key_file),
        "FLEET_COORDINATOR_KEYS_DIR": str(tmp_path / "coordinators"),
        "FLEET_CATALOGUE_COMMIT": "a" * 40,
        "JWT_ALGORITHM": "HS256",
        "JWT_SECRET_KEY": secret,
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("PAPERCLIP_AGENT_ID", raising=False)
    BaseSettings.clear_instances()
    return jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "role": "admin",
            "iss": "mandate",
            "aud": "drivestream",
            "exp": datetime.now(UTC) + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )


async def test_registering_with_the_provisioner_closed_is_a_503_that_names_it_and_writes_nothing(
    postgres: PostgresService,
    mandate_identity: MandateIdentity,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.app import create_app
    from src.di.dependency_container import reset_container

    token = _api_env(monkeypatch, tmp_path, mandate_identity, key_present=False)
    reset_container()
    try:
        with TestClient(create_app()) as client:
            answer = client.post(
                "/api/v1/programmes",
                json={
                    "meta_repo": "mandate-sandbox-meta",
                    "paperclip_company_id": mandate_identity.company_id,
                },
                headers={"Authorization": f"Bearer {token}"},
            )
        assert answer.status_code == 503, answer.text
        assert "PaperclipProvisioningService" in answer.text
        async with postgres.get_session() as session:
            assert await FleetRepository().coordinated_programmes(session) == []
            rows = await session.execute(text("select count(*) from fleet.onboardings"))
            assert rows.scalar_one() == 0
    finally:
        reset_container()
        BaseSettings.clear_instances()


def test_the_api_opens_its_clients_in_its_real_lifespan(
    journey_stack: StackAddresses,
    mandate_identity: MandateIdentity,
    test_app_credentials: AppCredentials,
    database: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.app import create_app
    from src.di.dependency_container import reset_container

    signer = signer_secrets_folder(Path.home())
    key_file = tmp_path / "provisioner.key"
    shutil.copy(mandate_identity.token_file, key_file)
    secret = "journey-secret-" + uuid.uuid4().hex
    for name, value in {
        "GITHUB_APP_APP_ID_FILE": str(signer / "github-app-id"),
        "GITHUB_APP_INSTALLATION_ID_FILE": str(signer / "github-app-installation-id"),
        "GITHUB_APP_PRIVATE_KEY_FILE": str(sorted(signer.glob("*.pem"))[0]),
        "FLEET_PAPERCLIP_BASE_URL": mandate_identity.base_url,
        "FLEET_PROVISIONER_KEY_FILE": str(key_file),
        "FLEET_COORDINATOR_KEYS_DIR": str(tmp_path / "coordinators"),
        "FLEET_CATALOGUE_COMMIT": "a" * 40,
        "JWT_ALGORITHM": "HS256",
        "JWT_SECRET_KEY": secret,
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("PAPERCLIP_AGENT_ID", raising=False)
    BaseSettings.clear_instances()
    reset_container()
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "role": "admin",
            "iss": "mandate",
            "aud": "drivestream",
            "exp": datetime.now(UTC) + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )
    try:
        with TestClient(create_app()) as client:
            answer = client.post(
                "/api/v1/programmes",
                json={
                    "meta_repo": "mandate-sandbox-meta",
                    "paperclip_company_id": mandate_identity.company_id,
                },
                headers={"Authorization": f"Bearer {token}"},
            )
        assert "not initialised" not in answer.text, answer.text
        assert answer.status_code == 202, answer.text
    finally:
        reset_container()
        BaseSettings.clear_instances()
