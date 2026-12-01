"""What a holder's v3 signoff carries in the sandbox journeys: the contract's attestation over a
real file of the pull request's head, with its digest read from GitHub at that head."""

import hashlib
from collections.abc import Sequence

import httpx

from src.engine.gates.merge_rules import attestation_body
from src.models.gate_models import PullRequestRef
from src.models.signoff_models import (
    CONTRACT_VERSION,
    Attestation,
    AttestationStamp,
    AttestedUpstream,
)

OWNER = "drivestream-lab"
ARTIFACT_PATH = "README.md"
"""A file every sandbox repository holds on develop, so every pull request's head carries it."""


def file_digest_at(repo: str, token: str, path: str, ref: str) -> str:
    """SHA-256 of the stored bytes of a file at a commit, as GitHub serves them."""
    reply = httpx.get(
        f"https://api.github.com/repos/{OWNER}/{repo}/contents/{path}",
        params={"ref": ref},
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json"},
        timeout=30,
    )
    reply.raise_for_status()
    return hashlib.sha256(reply.content).hexdigest()


def journey_attestation(
    repo: str,
    number: int,
    head: str,
    gate: str,
    token: str,
    upstream: Sequence[tuple[PullRequestRef, str]] = (),
) -> Attestation:
    """The attestation of a holder signing `gate` on this head, covering README.md."""
    qualified = f"{OWNER}/{repo}"
    return Attestation(
        initiative="INIT-JOURNEY",
        gate=gate,
        repo=qualified,
        pull_request=number,
        head=head,
        digests={ARTIFACT_PATH: file_digest_at(repo, token, ARTIFACT_PATH, head)},
        artifact_paths=(ARTIFACT_PATH,),
        upstream_heads=tuple(
            AttestedUpstream(repo=f"{OWNER}/{ref.repo}", pull_request=ref.number, head=head_)
            for ref, head_ in upstream
        ),
        stamp=AttestationStamp(
            contract_version=CONTRACT_VERSION,
            skill="sign-gate",
            skill_version="3.0.0-rc.1",
            profile="mandate",
            kind="initiative",
            repo=qualified,
            role="design-decider",
            model="journey",
        ),
    )


def signed_attestation_text(
    repo: str,
    number: int,
    head: str,
    gate: str,
    token: str,
    upstream: Sequence[tuple[PullRequestRef, str]] = (),
) -> str:
    """The Approve body of a holder signing `gate` on this head, covering README.md."""
    return attestation_body(journey_attestation(repo, number, head, gate, token, upstream))
