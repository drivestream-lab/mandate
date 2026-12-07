"""Contract: the real prayog-skills v3.0.0-rc.7 files load through the production repository
access into models that refuse unknown fields, pass every rule Mandate applies, and are the files
the lane-rc7 fixture copies."""

from pathlib import Path

import pytest

from src.engine.workflows.contract_rules import (
    CONTRACT_PATH,
    WORKFLOW_PATH,
    contract_refusals,
    parse_contract,
    parse_workflow,
)
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService

pytestmark = [pytest.mark.req("REQ-22"), pytest.mark.req("REQ-32"), pytest.mark.req("REQ-123")]

_SKILLS = "drivestream-lab/prayog-skills"
_PINNED_COMMIT = "7a1dd092ed75bf2535e961219ac2644601017855"
_FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "lane-rc7"


async def test_the_real_rc7_files_load_and_match_the_fixture(
    repository_access: GitHubRepositoryAccessService,
) -> None:
    contract_text = await repository_access.read_file(_SKILLS, CONTRACT_PATH, _PINNED_COMMIT)
    workflow_text = await repository_access.read_file(_SKILLS, WORKFLOW_PATH, _PINNED_COMMIT)
    contract, workflow = parse_contract(contract_text), parse_workflow(workflow_text)

    assert contract_refusals(contract, workflow, "sdd-delivery/v3") == ()
    assert contract_text == (_FIXTURE / CONTRACT_PATH).read_text("utf-8")
    assert workflow_text == (_FIXTURE / WORKFLOW_PATH).read_text("utf-8")
