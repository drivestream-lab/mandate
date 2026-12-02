"""Recomputes attested digests from the commit's tree at the attested head.

Content comes only from the git objects of that commit, read through GitHub one directory at a
time (a cut-off listing raises), never from a working tree or a branch name. A refusal is a
reason that names the path; a read that fails raises, and the check fails on the head.
"""

from collections.abc import Sequence
from typing import Protocol

from src.engine.gates.digest_rules import (
    FILE_MODES,
    SUBMODULE_MODE,
    SYMLINK_MODE,
    artifact_path_problem,
    directory_problem,
    file_digest,
    folder_digest,
    lookup_path,
    name_problem,
)
from src.models.signoff_models import TreeEntry


class TreeReader(Protocol):
    """Reads git objects of a repository of the programme's organisation."""

    async def read_commit_tree(self, repo: str, commit: str) -> str: ...

    async def read_tree(self, repo: str, tree_sha: str) -> tuple[TreeEntry, ...]: ...

    async def read_blob(self, repo: str, blob_sha: str) -> bytes: ...


async def recompute_digests(
    reader: TreeReader, repo: str, commit: str, paths: Sequence[str]
) -> dict[str, str] | str:
    """The digest of each attested path at the commit, keyed as attested, or the reason one
    cannot be computed."""
    root = await reader.read_commit_tree(repo, commit)
    found: dict[str, str] = {}
    for path in paths:
        problem = artifact_path_problem(path)
        if problem is not None:
            return problem
        entry = await _find(reader, repo, root, lookup_path(path).split("/"))
        if entry is None:
            return f"{path} is not in the commit {commit}"
        shape = directory_problem(path, entry.type == "tree")
        if shape is not None:
            return shape
        if entry.type == "tree":
            files = await _files(reader, repo, entry.sha, lookup_path(path) + "/")
            if isinstance(files, str):
                return files
            if not files:
                return f"{path} holds no file"
            found[path] = folder_digest(files)
        else:
            kind = _unsupported(entry, path)
            if kind is not None:
                return kind
            found[path] = file_digest(await reader.read_blob(repo, entry.sha))
    return found


async def _find(
    reader: TreeReader, repo: str, root: str, segments: Sequence[str]
) -> TreeEntry | None:
    tree = root
    entry: TreeEntry | None = None
    for index, segment in enumerate(segments):
        entry = next((e for e in await reader.read_tree(repo, tree) if e.name == segment), None)
        if entry is None:
            return None
        if index < len(segments) - 1:
            if entry.type != "tree":
                return None
            tree = entry.sha
    return entry


def _unsupported(entry: TreeEntry, path: str) -> str | None:
    """Why an entry cannot be digested: a symlink or a submodule is refused, stricter than the
    contract, because its content is not what the path names."""
    if entry.mode == SYMLINK_MODE:
        return f"{path} is a symlink, which Mandate refuses to digest"
    if entry.mode == SUBMODULE_MODE or entry.type == "commit":
        return f"{path} is a submodule, which Mandate refuses to digest"
    if entry.type != "blob" or entry.mode not in FILE_MODES:
        return f"{path} is not a regular file"
    return None


async def _files(reader: TreeReader, repo: str, tree_sha: str, prefix: str) -> dict[str, str] | str:
    """Every file under a directory, by repo-root path, or the reason one is refused."""
    files: dict[str, str] = {}
    for entry in await reader.read_tree(repo, tree_sha):
        path = prefix + entry.name
        problem = name_problem(entry.name)
        if problem is not None:
            return f"the path {path!r} {problem}"
        if entry.type == "tree":
            inner = await _files(reader, repo, entry.sha, path + "/")
            if isinstance(inner, str):
                return inner
            files.update(inner)
            continue
        unsupported = _unsupported(entry, path)
        if unsupported is not None:
            return unsupported
        files[path] = file_digest(await reader.read_blob(repo, entry.sha))
    return files


async def file_digest_if_present(
    reader: TreeReader, repo: str, commit: str, path: str
) -> str | None:
    """The digest of a regular file at the commit, None when the path is not there; a path that is
    there but is not a regular file raises."""
    problem = artifact_path_problem(path)
    if problem is not None:
        raise ValueError(problem)
    root = await reader.read_commit_tree(repo, commit)
    entry = await _find(reader, repo, root, lookup_path(path).split("/"))
    if entry is None:
        return None
    unsupported = _unsupported(entry, path)
    if unsupported is not None:
        raise ValueError(unsupported)
    return file_digest(await reader.read_blob(repo, entry.sha))
