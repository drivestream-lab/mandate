"""Collection of the journeys under each App, with fake id files and no keys, no network."""

import os
import re
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_GATE_FOLDER = "tests/journeys/sign_a_gate"
_JOURNEYS = _ROOT / "tests" / "journeys"


def _home_with_apps(tmp_path: Path) -> Path:
    for name, app_id in (("test", "5832609"), ("test-2", "6004109")):
        folder = tmp_path / ".mandate" / "secrets" / name
        folder.mkdir(parents=True)
        (folder / "github-app-id").write_text(app_id, encoding="utf-8")
    return tmp_path


def _collect(home: Path, app: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "GH_TOKEN")}
    env.update(HOME=str(home), MANDATE_JOURNEY_TEST_APP=app)
    env.pop("MANDATE_TEST_SECRETS_DIR", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *args],
        cwd=_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_gate_journey_under_a_pool_app_stops_collection(tmp_path: Path) -> None:
    done = _collect(_home_with_apps(tmp_path), "test-2", _GATE_FOLDER)
    assert done.returncode == 2
    assert "must run as mandate-test" in done.stdout + done.stderr


def test_a_gate_journey_under_the_gate_app_is_collected(tmp_path: Path) -> None:
    done = _collect(_home_with_apps(tmp_path), "test", _GATE_FOLDER)
    assert done.returncode == 0, done.stdout


def test_deselecting_gate_journeys_lets_a_pool_app_collect(tmp_path: Path) -> None:
    done = _collect(_home_with_apps(tmp_path), "test-2", str(_JOURNEYS), "-m", "not gate_app_only")
    assert done.returncode == 0, done.stdout
    assert "sign_a_gate" not in done.stdout


def test_an_unknown_app_name_fails_with_a_usage_error(tmp_path: Path) -> None:
    done = _collect(_home_with_apps(tmp_path), "test-9", _GATE_FOLDER)
    assert done.returncode == 4
    assert "INTERNALERROR" not in done.stdout + done.stderr


def test_no_journey_code_hard_codes_a_secrets_folder() -> None:
    """Only journey_support builds a secrets path; every fixture takes it from the selected App."""
    offenders = [
        str(path.relative_to(_ROOT))
        for path in _JOURNEYS.rglob("*.py")
        if path.name != "journey_support.py"
        and re.search(r'"\.mandate"|"secrets"|/ "test"', path.read_text(encoding="utf-8"))
    ]
    assert offenders == [], f"hard-coded secrets folders: {offenders}"
