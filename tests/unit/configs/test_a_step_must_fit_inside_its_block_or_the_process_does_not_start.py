"""ER-09: a step timeout that does not fit inside the block's activity timeout (with the desk
margin) is refused when the settings load, so Temporal never cuts a step off with its own timeout.
"""

import pytest
from pydantic import ValidationError

from src.configs.lane_settings import LaneSettings

pytestmark = pytest.mark.req("REQ-23")


def test_the_defaults_fit() -> None:
    LaneSettings()


def test_a_step_timeout_that_leaves_no_room_for_the_margin_is_refused() -> None:
    with pytest.raises(ValidationError, match="does not fit inside"):
        LaneSettings(
            step_timeout_seconds=10_600, desk_margin_seconds=300, block_timeout_seconds=10_800
        )


def test_a_step_timeout_that_fits_exactly_is_accepted() -> None:
    LaneSettings(step_timeout_seconds=10_500, desk_margin_seconds=300, block_timeout_seconds=10_800)
