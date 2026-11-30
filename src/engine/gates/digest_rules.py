"""The attestation digest rule of delivery-contract v3 (`records.attestation.digest`). Pure.

A file's digest is the SHA-256 of its stored bytes. A folder's digest is the SHA-256 of its
files' lines, each "{repo-root path} {file digest}", sorted by path, joined by a newline, with a
trailing newline. Paths are compared as exact UTF-8 bytes: no case folding, no normalisation.
Where the content is read (the commit's tree) is not this module's business.
"""

import hashlib
import unicodedata
from collections.abc import Mapping

NON_FILE_ARTIFACTS = frozenset({"pull-request", "mandate-verify-bundle", "github-deployment"})
"""Contract artifact paths that name no file; they have no digest rule until W3."""

NON_FILE_REASON = "non-file artifact not supported until W3"
SYMLINK_MODE = "120000"
SUBMODULE_MODE = "160000"
FILE_MODES = frozenset({"100644", "100755"})


def file_digest(content: bytes) -> str:
    """Hex SHA-256 of the stored bytes: no decoding, no newline changes."""
    return hashlib.sha256(content).hexdigest()


def folder_digest(files: Mapping[str, str]) -> str:
    """Hex SHA-256 over the sorted "{path} {file digest}" lines of the folder's files."""
    lines = [f"{path} {files[path]}" for path in sorted(files, key=lambda p: p.encode("utf-8"))]
    return hashlib.sha256(("\n".join(lines) + "\n").encode("utf-8")).hexdigest()


def name_problem(name: str) -> str | None:
    """Why a path segment cannot be part of a digested path, or None."""
    if name == "" or name in (".", ".."):
        return "has an empty, . or .. segment"
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return "is not valid UTF-8"
    if any(unicodedata.category(char) == "Cc" for char in name):
        return "has a control character"
    return None


def artifact_path_problem(path: str) -> str | None:
    """Why an attested artifact path cannot be digested, or None. One trailing slash is allowed
    (a directory as the contract writes it); it is kept in the attestation and stripped here."""
    if path in NON_FILE_ARTIFACTS:
        return f"{path}: {NON_FILE_REASON}"
    for segment in path.removesuffix("/").split("/"):
        problem = name_problem(segment)
        if problem is not None:
            return f"the path {path!r} {problem}"
    return None


def lookup_path(path: str) -> str:
    """The path as the tree names it: without the one trailing slash."""
    return path.removesuffix("/")


def digest_mismatch(attested: Mapping[str, str], recomputed: Mapping[str, str]) -> str | None:
    """The first path whose attested digest is not the recomputed one, or None.

    Every attested path must have been recomputed; an extra recomputed path is ignored.
    """
    for path in sorted(attested):
        if path not in recomputed:
            return f"{path} was not recomputed from the commit"
        if attested[path] != recomputed[path]:
            return f"the digest attested for {path} is not the digest of its content at the head"
    return None


def directory_problem(path: str, is_tree: bool) -> str | None:
    """Why the path and what the commit holds there disagree, or None.

    A trailing slash promises a directory. A directory written without one is read as a folder
    all the same, as the contract's own worked example writes it; a file is never read as one.
    """
    if path.endswith("/") and not is_tree:
        return f"{path} names a directory but is not one"
    return None
