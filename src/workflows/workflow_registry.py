"""Every workflow the worker registers."""

from src.workflows.initiative_workflow import InitiativeWorkflow
from src.workflows.programme_workflow import ProgrammeWorkflow

WORKFLOWS: tuple[type[InitiativeWorkflow] | type[ProgrammeWorkflow], ...] = (
    InitiativeWorkflow,
    ProgrammeWorkflow,
)
