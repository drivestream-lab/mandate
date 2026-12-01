"""Builders for gate rules and v3 attestations, shared by the gate unit tests."""

from collections.abc import Sequence

import yaml

from src.models.ledger_models import RungType
from src.models.signoff_models import (
    Attestation,
    AttestationStamp,
    AttestedUpstream,
    GateIdType,
    GateRule,
)

OWNER = "drivestream-lab"
HEAD = "a" * 40
DIGEST = "c" * 64
UPSTREAM_HEAD = "d" * 40


def rule(
    gate: GateIdType = GateIdType.CLOSURE,
    rung: RungType = RungType.L2,
    holders: Sequence[str] = ("holder",),
    paths: Sequence[str] = ("p",),
    deciding_role: str | None = None,
) -> GateRule:
    return GateRule(
        gate=gate,
        branch="develop",
        rung=rung,
        holders=frozenset(holders),
        artifact_paths=tuple(paths),
        deciding_role=deciding_role,
    )


def stamp(repo: str = f"{OWNER}/r") -> AttestationStamp:
    return AttestationStamp(
        contract_version="3",
        skill="sign-gate",
        skill_version="3.0.0-rc.1",
        profile="mandate",
        kind="initiative",
        repo=repo,
        role="design-decider",
        model="m1",
    )


def attestation(
    head: str = HEAD,
    gate: str = "closure",
    repo: str = f"{OWNER}/r",
    number: int = 1,
    paths: Sequence[str] = ("p",),
    digests: dict[str, str] | None = None,
    upstream: Sequence[AttestedUpstream] = (),
) -> Attestation:
    return Attestation(
        initiative="INIT-X",
        gate=gate,
        repo=repo,
        pull_request=number,
        head=head,
        digests={path: DIGEST for path in paths} if digests is None else digests,
        artifact_paths=tuple(paths),
        upstream_heads=tuple(upstream),
        stamp=stamp(repo),
    )


def body_of(built: Attestation) -> str:
    """An Approve body carrying this attestation, as the contract writes it."""
    return yaml.safe_dump(
        {"attestation": built.model_dump(mode="json", by_alias=True)}, sort_keys=False
    )
