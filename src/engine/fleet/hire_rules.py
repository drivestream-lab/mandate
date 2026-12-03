"""Pure rules for the hire record of an enrolled agent. No IO.

Roles are fixed by the contract, so no one approves a hire. The contract only needs `hire` to be a
recorded decision of class design: the ledger entry names the role, the stance, the agent, the
persona, skills and card digests, the model, the budget and the rung.
"""

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime

from src.models.fleet_models import PlannedAgent
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference
from src.models.role_models import RoleCard

HIRE_OPTION = "hire"
DECLINE_OPTION = "decline"
ROLE_CARD_EVIDENCE = "role-card"
ENROLMENT_WORKFLOW = "fleet-enrolment/1"
_HIRED = "hired"


def hired_role_key(programme: str, role: str) -> str:
    """The role a hiring decision is recorded under (the same key the hiring question uses)."""
    return f"{_HIRED}:{programme}:{role}"


def sha256_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def skills_digest(files_by_skill: Mapping[str, Mapping[str, str]]) -> str:
    """One digest of the skills an agent holds: each skill's files, by path, in a fixed order."""
    canonical = {
        slug: {path: sha256_of(text) for path, text in sorted(files.items())}
        for slug, files in sorted(files_by_skill.items())
    }
    return sha256_of(json.dumps(canonical, sort_keys=True, separators=(",", ":")))


def enrolment_decision(
    programme: str,
    agent: PlannedAgent,
    agent_id: str,
    card: RoleCard,
    card_commit: str,
    skills_digest_hex: str,
    actor: str,
    onboarding_id: str,
    decided_at: datetime,
) -> DecisionRecord:
    """The hire of one agent into its contract role, as the enrolment records it."""
    facts = {
        "role": agent.role,
        "stance": agent.stance.value,
        "agent_id": agent_id,
        "model": agent.model,
        "budget_monthly_cents": agent.budget_monthly_cents,
        "rung": agent.rung.value,
        "persona": f"{agent.persona_file}@{agent.persona_version}",
        "persona_hash": agent.persona_hash,
        "skills_digest": skills_digest_hex,
        "card_digest": card.digest(),
        "card_commit": card_commit,
    }
    return DecisionRecord(
        actor=actor,
        role=hired_role_key(programme, agent.role),
        rung=agent.rung,
        options_offered=(
            DecisionOption(option_id=HIRE_OPTION, description="Hire the agent into the role"),
            DecisionOption(option_id=DECLINE_OPTION, description="Do not hire"),
        ),
        choice=HIRE_OPTION,
        reasons=(
            f"enrolled from the fleet catalogue as {agent.role} {agent.stance.value} "
            f"by {actor} (onboarding {onboarding_id})",
        ),
        evidence=(
            EvidenceReference(
                kind=ROLE_CARD_EVIDENCE,
                reference=f"{card.role}@v{card.version}",
                digest=card.digest(),
            ),
            EvidenceReference(
                kind="persona",
                reference=f"{agent.persona_file}@{agent.persona_version}",
                digest=agent.persona_hash,
            ),
            EvidenceReference(
                kind="skills",
                reference=",".join(agent.skills) or "none",
                digest=skills_digest_hex,
            ),
            EvidenceReference(
                kind="enrolment",
                reference=onboarding_id,
                digest=sha256_of(json.dumps(facts, sort_keys=True, separators=(",", ":"))),
            ),
        ),
        target_version=agent_id,
        workflow_version=ENROLMENT_WORKFLOW,
        model_version=agent.model,
        decided_at=decided_at,
    )


def hire_digest(record: DecisionRecord) -> str:
    """The digest the enrolment entry cites for one hire. It leaves out when the hire was decided,
    so the same hire has the same digest on a rerun."""
    stable = record.model_dump(mode="json", exclude={"decided_at"})
    return sha256_of(json.dumps(stable, sort_keys=True, separators=(",", ":")))
