"""File and folder digests follow the contract rule; its worked example is the shared test."""

import pytest

from src.engine.gates.digest_rules import (
    NON_FILE_REASON,
    artifact_path_problem,
    digest_mismatch,
    directory_problem,
    file_digest,
    folder_digest,
    lookup_path,
)

_DIR = "tests/fixtures/attestation-digest"
_HELLO = f"{_DIR}/hello.txt"
_WORLD = f"{_DIR}/nested/world.txt"
_EXAMPLE = "53b59f4608081cf3c7ae486be0d76284b8f1a3a1a3f3d56a473cfb438e0753cb"


@pytest.mark.req("REQ-42")
def test_the_contracts_worked_folder_example_gives_its_digest() -> None:
    files = {_HELLO: file_digest(b"hello\n"), _WORLD: file_digest(b"world\n")}
    assert files[_HELLO] == "5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03"
    assert files[_WORLD] == "e258d248fda94c63753607f7c4494ee0fcbe92f1a76bfdac795c9d84101eb317"
    assert folder_digest(files) == _EXAMPLE


@pytest.mark.req("REQ-42")
def test_the_order_files_are_listed_in_does_not_change_the_folder_digest() -> None:
    forward = {_HELLO: file_digest(b"hello\n"), _WORLD: file_digest(b"world\n")}
    backward = dict(reversed(list(forward.items())))
    assert folder_digest(backward) == folder_digest(forward) == _EXAMPLE


@pytest.mark.req("REQ-42")
def test_a_changed_renamed_or_added_file_changes_the_folder_digest() -> None:
    base = {_HELLO: file_digest(b"hello\n"), _WORLD: file_digest(b"world\n")}
    assert folder_digest({**base, _WORLD: file_digest(b"world")}) != _EXAMPLE
    assert folder_digest({**base, f"{_DIR}/x.txt": file_digest(b"")}) != _EXAMPLE
    renamed = {f"{_DIR}/Hello.txt": base[_HELLO], _WORLD: base[_WORLD]}
    assert folder_digest(renamed) != _EXAMPLE


@pytest.mark.req("REQ-42")
def test_a_single_file_folder_digest_is_not_the_file_digest() -> None:
    one = {_HELLO: file_digest(b"hello\n")}
    assert folder_digest(one) != one[_HELLO]


@pytest.mark.req("REQ-42")
def test_a_binary_file_is_digested_as_its_stored_bytes() -> None:
    binary = bytes(range(256)) + b"\xff\xfe\x00"
    assert file_digest(binary) == file_digest(bytes(binary))
    assert len(file_digest(binary)) == 64
    assert file_digest(b"a\r\nb") != file_digest(b"a\nb")


@pytest.mark.req("REQ-42")
def test_paths_compare_as_exact_bytes_without_case_folding_or_unicode_normalising() -> None:
    nfc, nfd = "caf\u00e9.md", "cafe\u0301.md"
    digest = file_digest(b"x")
    assert folder_digest({"Docs/a": digest}) != folder_digest({"docs/a": digest})
    assert folder_digest({nfc: digest}) != folder_digest({nfd: digest})


@pytest.mark.req("REQ-42")
def test_a_trailing_slash_names_a_directory_and_is_allowed_once() -> None:
    assert artifact_path_problem("tests/acceptance/X/") is None
    assert lookup_path("tests/acceptance/X/") == "tests/acceptance/X"
    assert lookup_path("docs/spec.md") == "docs/spec.md"
    assert artifact_path_problem("tests/acceptance/X//") is not None


@pytest.mark.req("REQ-42")
@pytest.mark.parametrize(
    "path", ["", "/abs", "a//b", "a/./b", "a/../b", "a/b\nc", "a/\rb", "a/\x00b", "a/\x7fb"]
)
def test_an_ambiguous_or_control_character_path_is_refused(path: str) -> None:
    assert artifact_path_problem(path) is not None


@pytest.mark.req("REQ-42")
@pytest.mark.parametrize("path", ["pull-request", "mandate-verify-bundle", "github-deployment"])
def test_a_non_file_contract_artifact_is_refused_until_w3(path: str) -> None:
    problem = artifact_path_problem(path)
    assert problem is not None and NON_FILE_REASON in problem


@pytest.mark.req("REQ-42")
def test_a_wrong_digest_or_an_unrecomputed_path_is_refused_naming_the_path() -> None:
    right = {"a.md": "1" * 64, "b/": "2" * 64}
    assert digest_mismatch(right, {**right, "extra": "3" * 64}) is None
    wrong = digest_mismatch(right, {"a.md": "9" * 64, "b/": "2" * 64})
    assert wrong is not None and "a.md" in wrong
    missing = digest_mismatch(right, {"a.md": "1" * 64})
    assert missing is not None and "b/" in missing


@pytest.mark.req("REQ-42")
def test_a_directory_written_without_a_slash_is_read_as_a_folder_and_a_file_never_is() -> None:
    assert directory_problem("tests/acceptance/X/", True) is None
    assert directory_problem("tests/acceptance/X", True) is None
    assert directory_problem("docs/spec.md", False) is None
    problem = directory_problem("docs/spec.md/", False)
    assert problem is not None and "names a directory but is not one" in problem
