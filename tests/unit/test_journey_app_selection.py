from pathlib import Path

import pytest

from tests.journeys.journey_support import (
    GATE_APP_ID,
    JourneyAppType,
    gate_app_refusal,
    secrets_folder_for,
    selected_test_app,
)


def test_the_default_app_is_the_gate_app() -> None:
    assert selected_test_app({}) is JourneyAppType.TEST


@pytest.mark.parametrize("name", ["test-2", "test-3", "test-4"])
def test_a_pool_app_is_selected_by_name(name: str) -> None:
    assert selected_test_app({"MANDATE_JOURNEY_TEST_APP": name}).value == name


def test_an_unknown_app_name_is_refused() -> None:
    with pytest.raises(RuntimeError, match="not one of"):
        selected_test_app({"MANDATE_JOURNEY_TEST_APP": "test-9"})


def test_each_app_reads_its_own_folder() -> None:
    home = Path("/h")
    assert secrets_folder_for(JourneyAppType.TEST_3, {}, home) == home / ".mandate/secrets/test-3"
    override = {"MANDATE_TEST_SECRETS_DIR": "/x"}
    assert secrets_folder_for(JourneyAppType.TEST, override, home) == Path("/x")


def test_a_gate_journey_runs_only_as_the_gate_app() -> None:
    assert gate_app_refusal(JourneyAppType.TEST, GATE_APP_ID) is None
    assert gate_app_refusal(JourneyAppType.TEST_2, "6004109") is not None
    assert gate_app_refusal(JourneyAppType.TEST, "6004109") is not None
