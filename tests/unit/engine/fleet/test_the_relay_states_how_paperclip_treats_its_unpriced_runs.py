"""Mandate's relay calls no model, so Paperclip can price none of its runs. Under Paperclip's
default policy for unpriced usage the relay's first run trips its hard stop and Mandate can write
nothing more, so the catalogue states the policy and onboarding sends it. That Paperclip accepts it
and the relay keeps working is checked live by the enrol journeys."""

import json

import pytest
import yaml
from pydantic import ValidationError

from src.models.fleet_models import Catalogue, UnpricedUsageType
from src.models.provisioning_models import BudgetPolicyRequest
from tests.unit.engine.fleet.fleet_support import catalogue, catalogue_text

pytestmark = pytest.mark.req("REQ-05")


def test_the_catalogue_lets_the_relay_run_unpriced_and_leaves_no_default() -> None:
    assert catalogue().delivery_coordinator.unpriced_usage is UnpricedUsageType.ALLOW
    raw = yaml.safe_load(catalogue_text())
    del raw["delivery_coordinator"]["unpriced_usage"]
    with pytest.raises(ValidationError, match="unpriced_usage"):
        Catalogue.model_validate(raw)


def test_the_policy_is_sent_with_paperclips_names_and_keeps_the_hard_stop() -> None:
    request = BudgetPolicyRequest(
        scope_id="agent-1", amount=100, unpriced_usage_policy=UnpricedUsageType.ALLOW
    )
    assert json.loads(request.to_json()) == {
        "scopeType": "agent",
        "scopeId": "agent-1",
        "amount": 100,
        "hardStopEnabled": True,
        "unpricedUsagePolicy": "allow",
    }
