"""A contract or workflow with a key the rc.5 models do not describe is refused, naming the key."""

import pytest
import yaml

from src.engine.workflows.contract_rules import (
    ContractRefusedError,
    parse_contract,
    parse_workflow,
)
from tests.unit.engine.workflows.step_support import CONTRACT_TEXT

pytestmark = pytest.mark.req("REQ-22")

_WORKFLOW = """
id: sdd-delivery
contract: sdd-delivery/v3
entrypoints: {meta-pm: write-prd}
nodes:
  write-prd:
    type: skill
    produces: [prd]
    outcomes: {pass: stop}
  stop: {type: stop, reason: recorded}
kinds:
  initiative:
    graph:
      - {block: step}
"""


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
    document = yaml.safe_load(_WORKFLOW)
    document["parallelism"] = 3
    with pytest.raises(ContractRefusedError, match="parallelism"):
        parse_workflow(yaml.safe_dump(document))
    document = yaml.safe_load(_WORKFLOW)
    document["nodes"]["write-prd"]["retries"] = 3
    with pytest.raises(ContractRefusedError, match="retries"):
        parse_workflow(yaml.safe_dump(document))


def test_the_rc5_artifact_and_node_fields_load() -> None:
    contract = parse_contract(
        _contract_with(("artifacts", "prd"), "lifecycle").replace(
            "lifecycle: x", "lifecycle: walk-time"
        )
    )
    assert contract.artifacts["prd"].lifecycle is not None
    workflow = parse_workflow(
        _WORKFLOW.replace(
            "    produces: [prd]\n",
            "    produces: [prd]\n    profile: meta-pm\n    dispatch: manual\n"
            "    forge: {commit_workspace: required}\n",
        )
    )
    forge = workflow.nodes["write-prd"].forge
    assert forge is not None and forge.commit_workspace == "required"
