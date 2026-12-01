"""The name of the run a gate decision starts is what makes a decision seen twice resume once."""

from uuid import uuid4

import pytest

from src.business_services.runner.gate_resume_service import resume_run_name


@pytest.mark.req("REQ-21")
def test_one_decision_has_one_run_name_and_another_decision_another() -> None:
    item = uuid4()
    assert resume_run_name(item, "outline", "g1") == resume_run_name(item, "outline", "g1")
    assert resume_run_name(item, "outline", "g1") != resume_run_name(item, "outline", "g2")
    assert resume_run_name(item, "outline", "g1") != resume_run_name(uuid4(), "outline", "g1")
