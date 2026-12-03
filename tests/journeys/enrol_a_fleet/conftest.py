"""Fixtures for enrolling a fleet: the board's desk on the run's Paperclip, with a provisioner."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from pytest import TempPathFactory

from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.enrol_a_fleet.support import ProvisionerDesk
from tests.journeys.hire_a_role.conftest import (
    agent_host,
    app_postgres,
    mandate_identity,
    paperclip,
    throwaway_database,
)
from tests.journeys.onboard_a_programme.conftest import (
    meta_commit_pinning_a_missing_tag,
    repository_access,
)

__all__ = [
    "agent_host",
    "app_postgres",
    "mandate_identity",
    "meta_commit_pinning_a_missing_tag",
    "paperclip",
    "repository_access",
    "throwaway_database",
]


@pytest.fixture(scope="session")
def provisioner_desk(
    mandate_identity: MandateIdentity, tmp_path_factory: TempPathFactory
) -> Iterator[ProvisionerDesk]:
    desk = ProvisionerDesk(mandate_identity, tmp_path_factory.mktemp("provisioner-keys"))
    try:
        yield desk
    finally:
        desk.close()


@pytest.fixture(scope="session")
def provisioner_key_file(
    mandate_identity: MandateIdentity, provisioner_desk: ProvisionerDesk
) -> Path:
    """The provisioner's board key for the run's company, as a file."""
    return provisioner_desk.provision(mandate_identity.company_id)
