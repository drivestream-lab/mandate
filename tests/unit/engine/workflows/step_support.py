"""The pinned delivery contract (prayog-skills v3.0.0-rc.7) for the unit tests that read one."""

from pathlib import Path

from src.engine.workflows.contract_rules import parse_contract
from src.models.contract_models import DeliveryContract

FIXTURE = Path(__file__).resolve().parents[3] / "fixtures" / "lane-rc7"
CONTRACT_TEXT = (FIXTURE / "delivery-contract.yaml").read_text("utf-8")
WORKFLOW_TEXT = (FIXTURE / "workflow.yaml").read_text("utf-8")


def contract() -> DeliveryContract:
    return parse_contract(CONTRACT_TEXT)
