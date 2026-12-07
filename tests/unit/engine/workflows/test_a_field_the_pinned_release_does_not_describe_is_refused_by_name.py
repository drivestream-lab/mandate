"""A contract or workflow with a key the rc.7 models do not describe is refused, naming the key."""

import pytest
import yaml

from src.engine.workflows.contract_rules import (
    ContractRefusedError,
    parse_contract,
    parse_workflow,
)
from tests.unit.engine.workflows.step_support import CONTRACT_TEXT, WORKFLOW_TEXT

pytestmark = pytest.mark.req("REQ-22")


def _contract_with(path: tuple[str, ...], key: str) -> str:
    document = yaml.safe_load(CONTRACT_TEXT)
    target = document
    for step in path:
        target = target[step]
    target[key] = "x"
    return yaml.safe_dump(document)


def test_an_unknown_top_level_contract_field_is_named() -> None:
    with pytest.raises(ContractRefusedError, match="swarm"):
        parse_contract(_contract_with((), "swarm"))


def test_an_unknown_field_of_an_artifact_is_named() -> None:
    with pytest.raises(ContractRefusedError, match="purge-after"):
        parse_contract(_contract_with(("artifacts", "prd"), "purge-after"))


def test_an_unknown_field_of_the_attestation_record_is_named() -> None:
    with pytest.raises(ContractRefusedError, match="signature"):
        parse_contract(_contract_with(("records", "attestation"), "signature"))


def test_an_unknown_workflow_field_and_node_field_are_named() -> None:
    document = yaml.safe_load(WORKFLOW_TEXT)
    document["parallelism"] = 3
    with pytest.raises(ContractRefusedError, match="parallelism"):
        parse_workflow(yaml.safe_dump(document))
    document = yaml.safe_load(WORKFLOW_TEXT)
    document["nodes"]["write-prd"]["retries"] = 3
    with pytest.raises(ContractRefusedError, match="retries"):
        parse_workflow(yaml.safe_dump(document))


def test_an_unknown_field_of_an_rc7_part_is_named() -> None:
    contract = yaml.safe_load(CONTRACT_TEXT)
    contract["close"]["drop_points"]["promote"]["when"] = "x"
    with pytest.raises(ContractRefusedError, match="when"):
        parse_contract(yaml.safe_dump(contract))
    contract = yaml.safe_load(CONTRACT_TEXT)
    contract["manifest"]["vocab"]["mood"] = ["calm"]
    with pytest.raises(ContractRefusedError, match="mood"):
        parse_contract(yaml.safe_dump(contract))
    for part, key in (("loop", "max-minutes"), ("forge", "auto_merge")):
        workflow = yaml.safe_load(WORKFLOW_TEXT)
        workflow["nodes"]["run-readiness"][part][key] = 1
        with pytest.raises(ContractRefusedError, match=key):
            parse_workflow(yaml.safe_dump(workflow))


def test_a_node_value_the_pin_does_not_define_is_refused() -> None:
    workflow = yaml.safe_load(WORKFLOW_TEXT)
    workflow["nodes"]["write-prd"]["dispatch"] = "whenever"
    with pytest.raises(ContractRefusedError, match="dispatch"):
        parse_workflow(yaml.safe_dump(workflow))
