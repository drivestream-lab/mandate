"""The pinned lanes (prayog-skills v3.0.0-rc.7), the hiring list and the persona library, for the
fleet rules."""

from pathlib import Path

from src.engine.fleet.lane_rules import derive_lane, stance_sources
from src.engine.fleet.plan_rules import read_catalogue
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.contract_models import WorkflowDefinition
from src.models.fleet_models import Catalogue, Lane, StanceSources
from src.models.role_models import ContractRoles

ROOT = Path(__file__).resolve().parents[4]
_FIXTURE = ROOT / "tests" / "fixtures" / "lane-rc7"

CONTRACT_TEXT = (_FIXTURE / "delivery-contract.yaml").read_text("utf-8")
WORKFLOW_TEXT = (_FIXTURE / "workflow.yaml").read_text("utf-8")


def workflow() -> WorkflowDefinition:
    return parse_workflow(WORKFLOW_TEXT)


def roles() -> ContractRoles:
    contract = parse_contract(CONTRACT_TEXT)
    return ContractRoles(
        core=contract.roles.core,
        deciders=contract.roles.deciders,
        optional=contract.roles.optional,
    )


def lane() -> Lane:
    return derive_lane(parse_contract(CONTRACT_TEXT), workflow(), "meta-pm")


def catalogue_text() -> str:
    return (ROOT / "fleet" / "catalogue.yaml").read_text(encoding="utf-8")


def catalogue() -> Catalogue:
    return read_catalogue(catalogue_text())


def sources() -> StanceSources:
    return stance_sources(parse_contract(CONTRACT_TEXT), workflow())


def personas() -> dict[str, str]:
    return {
        f"personas/{path.relative_to(ROOT / 'personas')}": path.read_text(encoding="utf-8")
        for path in sorted(
            [
                *(ROOT / "personas").glob("library/*.md"),
                *(ROOT / "personas").glob("shared/*.md"),
            ]
        )
        if path.name != "README.md"
    }
