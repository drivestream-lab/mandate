"""A Temporal worker for the lane in its own process, so a journey can kill it hard (SIGKILL).

It is started with LANE_WORKER_SPEC (a JSON file path), builds the same services as the fixtures
over the same stack and runs until it is killed. It holds the same real clients and nothing else."""

import asyncio
import json
import tempfile
import os
import sys
from pathlib import Path

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter

from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.configs.fleet_settings import FleetSettings
from src.configs.github_app_settings import GitHubAppSettings
from src.configs.paperclip_settings import PaperclipSettings
from src.database.postgres.connection_manager import PostgresConnectionManager
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.pin_tree_service import PinTreeService
from src.infra_services.postgres_service import PostgresService
from src.configs.pin_tree_settings import PinTreeSettings
from tests.journeys.journey_support import forge_secrets_folder, signer_secrets_folder
from tests.journeys.walk_the_pm_lane.assembly import assemble, journey_settings, make_worker


def _settings(folder: Path) -> GitHubAppSettings:
    return GitHubAppSettings(
        app_id_file=folder / "github-app-id",
        installation_id_file=folder / "github-app-installation-id",
        private_key_file=sorted(folder.glob("*.pem"))[0],
    )


async def main() -> None:
    spec = json.loads(Path(os.environ["LANE_WORKER_SPEC"]).read_text())
    postgres = PostgresService(PostgresConnectionManager())
    await postgres.initialize()
    paperclip = PaperclipService(PaperclipSettings.model_validate(spec["paperclip"]))
    await paperclip.initialize()
    github = GitHubAppService(_settings(signer_secrets_folder(Path.home())))
    await github.initialize()
    forge = GitHubForgeService(
        _settings(forge_secrets_folder(Path.home())), _settings(signer_secrets_folder(Path.home()))
    )
    await forge.initialize()
    agents = {(k.split("|")[0], k.split("|")[1]): v for k, v in spec["agents"].items()}
    # The stack's Paperclip, with Mandate's own key as the provisioner's (as in the lane fixture).
    board = PaperclipProvisioningService(
        FleetSettings(
            paperclip_base_url=spec["paperclip"]["base_url"],
            provisioner_key_file=Path(spec["paperclip"]["token_file"]),
            coordinator_keys_dir=Path(tempfile.mkdtemp(prefix="lane-coordinators-")),
            catalogue_commit="a" * 40,
        )
    )
    await board.initialize()
    service, _, _ = assemble(
        postgres,
        paperclip,
        github,
        forge,
        GitHubRepositoryAccessService(github),
        agents,
        journey_settings(on_failure=spec["on_failure"]),
        frozenset(spec["holders"]),
        board,
        Path(spec["desk_root"]),
        PinTreeService(PinTreeSettings.model_validate(spec["pin_tree"])),
    )
    client = await Client.connect(spec["temporal"], data_converter=pydantic_data_converter)
    async with make_worker(client, spec["queue"], service):
        print("worker ready", flush=True)
        await asyncio.Event().wait()


if __name__ == "__main__":
    sys.stdout.flush()
    asyncio.run(main())
