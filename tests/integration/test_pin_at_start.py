"""A deployment with a tampered pin file refuses to start (RTE-01, ER-09): the worker process,
with the verify deployment's real settings and a copy of the pin directory whose workflow.yaml was
edited, opens its infrastructure, then stops at the pin check and names the file."""

import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from tests._helpers.pin_content import PIN_DIR, PIN_TAG

_START_TIMEOUT_SECONDS = 120


@pytest.mark.req("RTE-01")
def test_a_worker_with_a_tampered_pin_file_refuses_to_start(tmp_path: Path) -> None:
    pins = tmp_path / "pins"
    shutil.copytree(PIN_DIR, pins / PIN_TAG)
    workflow = pins / PIN_TAG / "workflow.yaml"
    workflow.write_text(
        workflow.read_text(encoding="utf-8").replace("max-attempts: 3", "max-attempts: 9", 1),
        encoding="utf-8",
    )
    environment = {
        **os.environ,
        "HIRING_CONFIG_DIR": str(pins),
        "TEMPORAL_TASK_QUEUE": f"mandate-pin-check-{uuid.uuid4().hex[:8]}",
        "DESK_ROOT": str(tmp_path / "desks"),
    }
    finished = subprocess.run(
        [sys.executable, "-m", "src.worker_main"],
        env=environment,
        capture_output=True,
        text=True,
        timeout=_START_TIMEOUT_SECONDS,
        check=False,
    )
    assert finished.returncode != 0, "the worker started on a tampered pin"
    assert "workflow.yaml is not the vendored file" in finished.stderr, finished.stderr[-2000:]
