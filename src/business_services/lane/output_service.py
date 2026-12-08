"""Reads what an agent left for a step. Everything read is untrusted text.

Two routes behind one interface. The primary is the issue's runtime workspace, through the
provisioner's board key and read only (the pinned release guards that route with a board check, so
the Coordinator's key is refused). The fallback is issue documents the producing agent attached,
under the key `document_key(path)`; a document written by any other agent does not count. Only the
paths the caller names are read, so what the agent does not name is never read at all.
"""

from collections.abc import Sequence
from typing import Protocol

from injector import NoInject, inject

from src.business_services.base_business_service import BaseBusinessService
from src.engine.lane.lane_rules import MAX_FILE_BYTES, document_key
from src.infra_services.paperclip_service import PaperclipService
from src.models.lane_models import AgentOutput


class WorkspaceReader(Protocol):
    """Reads a file of an issue's workspace with a board key; None when it is not there."""

    async def read_workspace_file(self, issue_id: str, path: str) -> str | None: ...


class AgentOutputService(BaseBusinessService):
    """Collects an agent's files for one step issue."""

    @inject
    def __init__(
        self, paperclip: PaperclipService, workspace: NoInject[WorkspaceReader | None] = None
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._workspace = workspace

    async def read(self, issue_id: str, agent_id: str, paths: Sequence[str]) -> AgentOutput:
        files: dict[str, str] = {}
        sources: dict[str, str] = {}
        for path in paths:
            found = await self._one(issue_id, agent_id, path, document_key(path))
            if found is not None:
                files[path], sources[path] = found
        return AgentOutput(files=files, sources=sources)

    async def _one(
        self, issue_id: str, agent_id: str, path: str, key: str
    ) -> tuple[str, str] | None:
        if self._workspace is not None:
            text = await self._workspace.read_workspace_file(issue_id, path)
            if text is not None and len(text.encode("utf-8")) <= MAX_FILE_BYTES:
                return text, "workspace"
        document = await self._paperclip.read_document(issue_id, key)
        editor = (
            None
            if document is None
            else (document.updated_by_agent_id or document.created_by_agent_id)
        )
        if document is None or editor != agent_id:
            return None
        text = document.text
        if text is None or len(text.encode("utf-8")) > MAX_FILE_BYTES:
            return None
        return text, "document"
