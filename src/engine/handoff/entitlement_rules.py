"""Who may hand off a step (HND-02). Pure.

Only the agent the open step is assigned to, from that step's issue, for that step's node. A call
from anyone else, from another issue or for another node is refused and recorded; Mandate never
accepts a handoff it cannot tie to the step it opened.
"""

from src.models.initiative_models import OpenStep
from src.models.workflow_models import ToolCall


def handoff_refusal(step: OpenStep | None, call: ToolCall) -> str | None:
    """Why the call may not hand off the open step, or None when it may."""
    if step is None:
        return f"{call.initiative} has no open step to hand off"
    if call.step != step.node:
        return f"the open step is {step.node}, not {call.step}"
    if call.issue_id != step.issue_id:
        return f"hand off from the step's issue {step.identifier}"
    if call.agent_id != step.agent_id:
        return f"only {step.persona}, assigned to {step.identifier}, may hand it off"
    return None
