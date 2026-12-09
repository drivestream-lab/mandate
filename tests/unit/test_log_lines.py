"""Deployed logs are one flat JSON object per line with the fields log search needs."""

import json

from src.logging.logging_setup import flat_json_line

_SERIALIZED = json.dumps(
    {
        "text": "ignored",
        "record": {
            "time": {"repr": "2026-12-09 10:00:00+00:00", "timestamp": 1.0},
            "level": {"name": "INFO", "no": 20, "icon": "i"},
            "message": "Started",
            "name": "src.app",
            "function": "lifespan",
            "line": 3,
            "extra": {"correlation_id": "c-1", "initiative": "INIT-X-001"},
            "exception": None,
        },
    }
)


def test_a_log_line_is_flat_json_with_service_environment_and_correlation() -> None:
    line = json.loads(flat_json_line(_SERIALIZED, "verify"))
    assert line["message"] == "Started"
    assert line["level"] == "INFO"
    assert line["service"] == "mandate"
    assert line["environment"] == "verify"
    assert line["correlation_id"] == "c-1"
    assert line["initiative"] == "INIT-X-001"
