"""The coordinator's key file is written privately in one step, and one that is empty or cannot be
read counts as missing."""

import os
import stat
from pathlib import Path

import pytest

from src.business_services.fleet.key_file import key_file_usable, store_key

pytestmark = pytest.mark.req("REQ-05")


def test_a_stored_key_is_private_and_leaves_no_temporary_file(tmp_path: Path) -> None:
    path = tmp_path / "company" / "coordinator.key"
    store_key(path, "a-key")
    assert path.read_text(encoding="utf-8") == "a-key"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(path.parent).st_mode) == 0o700
    assert [p.name for p in path.parent.iterdir()] == ["coordinator.key"]


def test_a_key_is_replaced_whole_by_the_next_one(tmp_path: Path) -> None:
    path = tmp_path / "coordinator.key"
    store_key(path, "first")
    store_key(path, "second")
    assert path.read_text(encoding="utf-8") == "second"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_a_missing_empty_blank_or_unreadable_file_is_not_a_key(tmp_path: Path) -> None:
    path = tmp_path / "coordinator.key"
    assert not key_file_usable(path)
    path.write_text("", encoding="utf-8")
    assert not key_file_usable(path)
    path.write_text("  \n", encoding="utf-8")
    assert not key_file_usable(path)
    path.write_bytes(b"\xff\xfe\x00")
    assert not key_file_usable(path)
    path.write_text("a-key", encoding="utf-8")
    path.chmod(0o600)
    assert key_file_usable(path)


def test_a_key_file_others_can_read_is_not_used(tmp_path: Path) -> None:
    path = tmp_path / "coordinator.key"
    path.write_text("a-key", encoding="utf-8")
    for mode in (0o644, 0o640, 0o604, 0o660):
        path.chmod(mode)
        assert not key_file_usable(path)
    path.chmod(0o400)
    assert key_file_usable(path)
