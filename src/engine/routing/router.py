"""The router (RTE-02, RTE-03, ER-14): where the lane goes after a step's outcome, read from the
pin's workflow.yaml nodes only. Pure.

From the node the pin names for the outcome:
- a skill node of the lane opens a step (a node that ran before opens its next round); a node with
  `loop.max-rounds` that has run that many rounds is not looped again: it escalates to its owner
  (on-exhausted escalate);
- a non-blocking gate whose outcomes all lead to one node is passed on the way (its decider's
  visit is G5's), and routing goes on from there;
- a blocking gate holds the lane at the gate;
- an external action opens an authorise step for the lane's owner when its authorization is
  explicit, and runs at once when it is automated;
- `stop` closes the lane;
- a skill node of another lane leaves this lane (the next lane opens in a later wave).
A node or outcome the pin does not define is refused, never defaulted.
"""

from src.engine.pin.pin_routes import PinRouteError, next_node, node
from src.models.initiative_models import RouteDecision, RouteKindType
from src.models.pin_models import AuthorizationType, Pin, WorkflowNodeType

_MAX_HOPS = 16


def route(
    pin: Pin, lane: str, from_node: str, outcome: str, rounds: dict[str, int]
) -> RouteDecision:
    """The decision for `from_node`'s `outcome` in `lane`; `rounds` counts each node's steps."""
    target = next_node(pin, from_node, outcome)
    passed: list[str] = []
    for _ in range(_MAX_HOPS):
        found = node(pin, target)
        if found.type is WorkflowNodeType.STOP:
            return RouteDecision(
                kind=RouteKindType.CLOSE_LANE, node=target, passed_gates=tuple(passed)
            )
        if found.type is WorkflowNodeType.SKILL:
            if found.lane != lane:
                return RouteDecision(
                    kind=RouteKindType.LEAVE_LANE, node=target, passed_gates=tuple(passed)
                )
            done = rounds.get(target, 0)
            if found.loop is not None and done >= found.loop.max_rounds:
                return RouteDecision(
                    kind=RouteKindType.ESCALATE,
                    node=target,
                    round=done,
                    passed_gates=tuple(passed),
                )
            return RouteDecision(
                kind=RouteKindType.OPEN_STEP,
                node=target,
                round=done + 1,
                passed_gates=tuple(passed),
            )
        if found.type is WorkflowNodeType.GATE:
            leads = sorted(set(found.outcomes.values()))
            if found.blocking or len(leads) != 1:
                return RouteDecision(
                    kind=RouteKindType.HOLD_AT_GATE, node=target, passed_gates=tuple(passed)
                )
            passed.append(target)
            target = leads[0]
            continue
        if found.type is WorkflowNodeType.EXTERNAL_ACTION:
            kind = (
                RouteKindType.AUTHORISE
                if found.authorization is AuthorizationType.EXPLICIT
                else RouteKindType.RUN_ACTION
            )
            done = rounds.get(target, 0)
            return RouteDecision(kind=kind, node=target, round=done + 1, passed_gates=tuple(passed))
        raise PinRouteError(f"node {target} is a {found.type}; the router has no move for it")
    raise PinRouteError(f"routing from {from_node} passed {_MAX_HOPS} gates without a step")
