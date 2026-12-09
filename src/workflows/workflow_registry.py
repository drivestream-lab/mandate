"""Every workflow the worker registers."""

from src.workflows.initiative_workflow import InitiativeWorkflow

WORKFLOWS: tuple[type[InitiativeWorkflow], ...] = (InitiativeWorkflow,)
