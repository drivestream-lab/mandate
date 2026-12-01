"""Pure rules for changes to a programme's setup. No IO.

A programme's repos, roles, decision owners and workflow version are what its configuration
says. When the configuration read now differs from the one last recorded, each difference is
named, and nothing goes on until a decision owner has recorded the change.
"""

import hashlib

from src.models.programme_models import ProgrammeConfig


def config_digest(config: ProgrammeConfig) -> str:
    return hashlib.sha256(config.model_dump_json().encode("utf-8")).hexdigest()


def programme_changes(recorded: ProgrammeConfig, current: ProgrammeConfig) -> tuple[str, ...]:
    """Each of repos, roles, owners and workflow version that differs, named."""
    changes: list[str] = []
    if set(recorded.repos) != set(current.repos):
        changes.append(f"repos: {sorted(recorded.repos)} -> {sorted(current.repos)}")
    if set(recorded.roles) != set(current.roles):
        changes.append("roles: the roles or the agents filling them changed")
    if recorded.decision_owners != current.decision_owners:
        changes.append("owners: a decision owner changed")
    if recorded.workflow != current.workflow:
        changes.append(
            f"workflow version: {recorded.workflow.contract}@{recorded.workflow.version} -> "
            f"{current.workflow.contract}@{current.workflow.version}"
        )
    return tuple(changes)
