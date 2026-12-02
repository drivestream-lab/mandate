"""What the PRD gate journeys share: a sandbox meta pull request whose files the author changes
the way the rc.5 skills do (candidates, the promoted PRD, the readiness papers, the drop), and
the signer's signoff over the promoted PRD."""

import base64
import time
from collections.abc import Sequence

import httpx
from pydantic import BaseModel, ConfigDict

from src.business_services.gates.gate_decision_check_service import ReadinessRequirement
from src.business_services.readiness.readiness_facts_service import ReadinessFactsService
from src.engine.gates.merge_rules import attestation_body
from src.models.gate_models import PullRequestRef
from src.models.ledger_models import RungType
from src.models.readiness_models import ReadinessPaths
from src.models.signoff_models import GateIdType, GateRule
from tests.journeys.sign_a_gate.conftest import SIGNER_LOGIN
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.v3_signoff import OWNER, file_digest_at, journey_attestation

META = "mandate-sandbox-meta"
INITIATIVE = "INIT-JOURNEY"
PATHS = ReadinessPaths(
    initiative=INITIATIVE,
    prd_template="docs/prd/{id}.md",
    questions_template="docs/readiness/{id}/questions.md",
)
OTHER_PATHS = PATHS.model_copy(update={"initiative": "INIT-OTHER"})
"""Another initiative's paths, for the case where facts for it must never satisfy this gate."""
PRD_PATH = PATHS.prd_path
CANDIDATE_PATH = f"docs/prd/{INITIATIVE}/1.md"
QUESTIONS_PATH = PATHS.questions_path
REPORT_PATH = f"docs/readiness/{INITIATIVE}/report.md"
VISIBLE_SECONDS = 240

PRD_RULE = GateRule(
    gate=GateIdType.PRD,
    branch="develop",
    rung=RungType.L2,
    holders=frozenset({SIGNER_LOGIN}),
    artifact_paths=(PRD_PATH,),
)
"""The PRD gate as configured for the journeys: the challenger App signs."""

QUESTION = """\
question: Does a refused sign leave the pull request as it was?
scenario: the check fails after the holder signed
example: the label and the Approve are taken back and the pull request stays ready
recommendation: A, because a ready pull request is what the contract opens
options:
  - id: A
    text: leave it ready
    pros: one state to reason about
    cons: a later sign must check again
  - id: B
    text: convert it back to draft
    pros: it looks unfinished
    cons: the contract opens ready pull requests and refuses a draft
raiser: product-manager
blocks: true
answer: "{answer}"
round: 1
"""


class _Head(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sha: str


class _Written(BaseModel):
    model_config = ConfigDict(extra="ignore")
    commit: _Head


class _Blob(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sha: str


class _PullHead(BaseModel):
    model_config = ConfigDict(extra="ignore")
    head: _Head
    draft: bool = False


class _Created(BaseModel):
    model_config = ConfigDict(extra="ignore")
    number: int


def _client(token: str) -> httpx.Client:
    return httpx.Client(
        base_url=f"https://api.github.com/repos/{OWNER}/{META}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=30,
    )


class PrdPull:
    """A ready pull request into develop whose branch the author writes and the signer signs."""

    def __init__(self, branch: str, author: str, signer: str, mandate: str) -> None:
        self.branch = branch
        self._author = author
        self._signer = signer
        self._mandate = mandate
        self.ref: PullRequestRef | None = None

    def write(self, path: str, text: str) -> str:
        """Create or replace a file on the branch; return the new head."""
        with _client(self._author) as client:
            existing = client.get(f"/contents/{path}", params={"ref": self.branch})
            body: dict[str, object] = {
                "message": f"journey writes {path}",
                "content": base64.b64encode(text.encode()).decode(),
                "branch": self.branch,
            }
            if existing.status_code == 200:
                body["sha"] = _Blob.model_validate_json(existing.content).sha
            reply = client.put(f"/contents/{path}", json=body).raise_for_status()
        return self._settled(_Written.model_validate_json(reply.content).commit.sha)

    def delete(self, path: str) -> str:
        """Delete a file on the branch; return the new head."""
        with _client(self._author) as client:
            sha = _Blob.model_validate_json(
                client.get(f"/contents/{path}", params={"ref": self.branch})
                .raise_for_status()
                .content
            ).sha
            reply = client.request(
                "DELETE",
                f"/contents/{path}",
                json={"message": f"journey drops {path}", "sha": sha, "branch": self.branch},
            ).raise_for_status()
        return self._settled(_Written.model_validate_json(reply.content).commit.sha)

    def open(self) -> PullRequestRef:
        """Open the pull request ready, as the contract's forge does."""
        with _client(self._author) as client:
            created = _Created.model_validate_json(
                client.post(
                    "/pulls",
                    json={
                        "title": f"[journey] {self.branch}",
                        "head": self.branch,
                        "base": "develop",
                        "draft": False,
                    },
                )
                .raise_for_status()
                .content
            )
        self.ref = PullRequestRef(repo=META, number=created.number)
        return self.ref

    def head_sha(self) -> str:
        assert self.ref is not None
        with _client(self._mandate) as client:
            reply = client.get(f"/pulls/{self.ref.number}").raise_for_status()
        return _PullHead.model_validate_json(reply.content).head.sha

    def is_draft(self) -> bool:
        assert self.ref is not None
        with _client(self._mandate) as client:
            reply = client.get(f"/pulls/{self.ref.number}").raise_for_status()
        return _PullHead.model_validate_json(reply.content).draft

    def has_file(self, path: str, head: str) -> bool:
        with _client(self._mandate) as client:
            return client.get(f"/contents/{path}", params={"ref": head}).status_code == 200

    def signer_signs_prd(self, upstream: Sequence[tuple[PullRequestRef, str]] = ()) -> str:
        """Label and Approve with an attestation over the promoted PRD; returns the head signed."""
        assert self.ref is not None
        head = self.head_sha()
        attested = journey_attestation(META, self.ref.number, head, "prd", self._mandate, upstream)
        attested = attested.model_copy(
            update={
                "artifact_paths": (PRD_PATH,),
                "digests": {PRD_PATH: file_digest_at(META, self._mandate, PRD_PATH, head)},
            }
        )
        with _client(self._signer) as client:
            client.post(
                f"/issues/{self.ref.number}/labels", json={"labels": ["prd/approved"]}
            ).raise_for_status()
            client.post(
                f"/pulls/{self.ref.number}/reviews",
                json={"commit_id": head, "event": "APPROVE", "body": attestation_body(attested)},
            ).raise_for_status()
        return head

    def close(self) -> None:
        if self.ref is not None:
            with _client(self._author) as client:
                client.patch(f"/pulls/{self.ref.number}", json={"state": "closed"})

    def _settled(self, pushed: str) -> str:
        """Wait until the pull request shows the pushed commit (once it is open)."""
        if self.ref is None:
            return pushed
        deadline = time.monotonic() + VISIBLE_SECONDS
        while time.monotonic() < deadline:
            if self.head_sha() == pushed:
                return pushed
            time.sleep(1)
        raise TimeoutError("the pull request did not move to the pushed commit")


class Readiness:
    """The recorder and the requirement the check is given, over one ledger."""

    def __init__(self, services: Services) -> None:
        self.facts = ReadinessFactsService(services.ledger)
        self.requirement = ReadinessRequirement(self.facts, PATHS)
