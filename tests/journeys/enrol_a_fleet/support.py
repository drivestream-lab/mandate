"""Pieces of the fleet enrolment journeys: a provisioner in a real Paperclip company, the
service over real GitHub and a real database, and readers of what Paperclip holds."""

import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from src.business_services.fleet.fleet_onboarding_service import FleetOnboardingService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.programmes.programme_from_meta_service import RepositoryAccess
from src.configs.fleet_settings import FleetSettings
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.di.modules.business_services_module import fleet_stamp
from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.infra_services.postgres_service import PostgresService
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.hire_a_role.support import role_service
from tests.journeys.sign_a_gate.support import Services

ROOT = Path(__file__).resolve().parents[3]
META_REPO = "mandate-sandbox-meta"
CATALOGUE_COMMIT = "e" * 40
_BASE_GRANTS = ["agents:create", "agents:configure", "skills:create", "users:manage_permissions"]


class ProvisionerDesk:
    """The board's hands on a real Paperclip: it creates companies and makes the provisioner a
    member with its grants and a board key, the way an operator would."""

    def __init__(self, identity: MandateIdentity, key_dir: Path) -> None:
        self._identity = identity
        self._key_dir = key_dir
        headers = {"Origin": identity.base_url}
        self._board = httpx.Client(base_url=identity.base_url, headers=headers, timeout=60)
        self._board.post(
            "/api/auth/sign-in/email",
            json={"email": identity.board_email, "password": identity.board_password},
        ).raise_for_status()
        self._prov = httpx.Client(base_url=identity.base_url, headers=headers, timeout=60)
        self._email = f"provisioner-{uuid.uuid4().hex[:8]}@journey.test"
        signed_up = self._prov.post(
            "/api/auth/sign-up/email",
            json={"email": self._email, "password": secrets.token_hex(16), "name": "Provisioner"},
        ).raise_for_status()
        self._user_id = str(signed_up.json()["user"]["id"])

    def new_company(self, name: str, prefix: str) -> str:
        reply = self._board.post("/api/companies", json={"name": name, "issuePrefix": prefix})
        return str(reply.raise_for_status().json()["id"])

    def provision(self, company_id: str) -> Path:
        """Make the provisioner an operator of the company with the four grants, mint its board
        key for the company and write it to a file (never printed)."""
        token = (
            self._board.post(
                f"/api/companies/{company_id}/invites",
                json={"allowedJoinTypes": "human", "humanRole": "operator"},
            )
            .raise_for_status()
            .json()["token"]
        )
        self._prov.post(
            f"/api/invites/{token}/accept", json={"requestType": "human"}
        ).raise_for_status()
        members = self._board.get(f"/api/companies/{company_id}/members").raise_for_status().json()
        member = next(m for m in members["members"] if m["principalId"] == self._user_id)
        self._board.patch(
            f"/api/companies/{company_id}/members/{member['id']}/role-and-grants",
            json={
                "membershipRole": "operator",
                "grants": [{"permissionKey": g, "scope": None} for g in _BASE_GRANTS],
            },
        ).raise_for_status()
        expires = (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        key = (
            self._prov.post(
                "/api/board-api-keys",
                json={"name": "journey", "requestedCompanyId": company_id, "expiresAt": expires},
            )
            .raise_for_status()
            .json()["token"]
        )
        path = self._key_dir / f"{company_id}.key"
        path.write_text(key, encoding="utf-8")
        path.chmod(0o600)
        return path

    def grant_provisioner(self, company_id: str, extra: str) -> None:
        """Give the provisioner one more grant on top of the four it needs."""
        members = self._board.get(f"/api/companies/{company_id}/members").raise_for_status().json()
        member = next(m for m in members["members"] if m["principalId"] == self._user_id)
        self._board.patch(
            f"/api/companies/{company_id}/members/{member['id']}/role-and-grants",
            json={
                "membershipRole": "operator",
                "grants": [{"permissionKey": g, "scope": None} for g in [*_BASE_GRANTS, extra]],
            },
        ).raise_for_status()

    def close(self) -> None:
        self._board.close()
        self._prov.close()


def fleet_settings(
    identity: MandateIdentity,
    key_file: Path,
    coordinators: Path,
    catalogue_file: Path | None = None,
    extra_grants: tuple[str, ...] | None = None,
) -> FleetSettings:
    fields: dict[str, object] = {
        "paperclip_base_url": identity.base_url,
        "provisioner_key_file": key_file,
        "coordinator_keys_dir": coordinators,
        "catalogue_commit": CATALOGUE_COMMIT,
        # The test stack has no company-shared Claude account and cannot make one: the journeys
        # that need the account's logic (waiting, binding) say so and turn this on.
        "require_shared_claude_account": False,
    }
    if catalogue_file is not None:
        fields["catalogue_file"] = catalogue_file
    if extra_grants is not None:
        fields["provisioner_extra_grants"] = extra_grants
    return FleetSettings.model_validate(fields)


async def enrolment_service(
    settings: FleetSettings,
    postgres: PostgresService,
    repositories: RepositoryAccess,
    enrolment_ledger: LedgerAppendService | None = None,
    provisioning: PaperclipProvisioningService | None = None,
) -> tuple[FleetOnboardingService, PaperclipProvisioningService, Services]:
    """The enrolment service over real Paperclip, GitHub and Postgres. A subclass of the real
    provisioning client (or ledger) may be given to make one call fail; nothing is replaced."""
    provisioning = (
        provisioning if provisioning is not None else PaperclipProvisioningService(settings)
    )
    await provisioning.initialize()
    services = Services(postgres)
    service = FleetOnboardingService(
        provisioning,
        repositories,
        enrolment_ledger if enrolment_ledger is not None else services.ledger,
        role_service(services),
        FleetRepository(),
        postgres,
        fleet_stamp(),
        settings,
    )
    return service, provisioning, services


def catalogue_version_line() -> str:
    """The catalogue's own `version:` line as it stands, so a journey never names a version."""
    text = (ROOT / "fleet" / "catalogue.yaml").read_text(encoding="utf-8")
    found = re.search(r"^version: \S+$", text, re.MULTILINE)
    assert found is not None, "the catalogue has no version line"
    return found.group(0)


def catalogue_variant(directory: Path, name: str, old: str, new: str) -> Path:
    """A copy of the catalogue with one piece of text replaced, written under the directory."""
    text = (ROOT / "fleet" / "catalogue.yaml").read_text(encoding="utf-8")
    assert old in text, f"the catalogue has no {old!r}"
    path = directory / f"{name}.yaml"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return path
