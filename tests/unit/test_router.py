"""The router walks the rc.7 pin's PM lane from workflow.yaml (RTE-02, RTE-03): each outcome to
the node the pin names, gates passed or held, the external action authorised, loops capped, and
nothing the pin does not define."""

import pytest

from src.engine.pin.pin_reader import read_pin
from src.engine.pin.pin_routes import PinRouteError
from src.engine.routing.router import route
from src.models.initiative_models import RouteKindType
from src.models.pin_models import Pin
from tests._helpers.pin_content import PIN_COMMIT, PIN_TAG, pin_file


@pytest.fixture
def pin() -> Pin:
    return read_pin(
        PIN_TAG, PIN_COMMIT, pin_file("workflow.yaml"), pin_file("delivery-contract.yaml")
    )


@pytest.mark.req("RTE-02")
def test_the_pm_lane_goes_where_the_pin_says(pin: Pin) -> None:
    after_outline = route(pin, "pm", "write-outline", "pass", {"write-outline": 1})
    assert after_outline.kind is RouteKindType.OPEN_STEP
    assert (after_outline.node, after_outline.round) == ("write-prd", 1)
    assert after_outline.passed_gates == ("outline",), "the non-blocking outline gate is passed"
    readiness = route(pin, "pm", "write-prd", "pass", {"write-prd": 1})
    assert (readiness.kind, readiness.node) == (RouteKindType.OPEN_STEP, "run-readiness")
    again = route(pin, "pm", "run-readiness", "findings", {"write-prd": 1, "run-readiness": 1})
    assert (again.kind, again.node, again.round) == (RouteKindType.OPEN_STEP, "write-prd", 2)
    reshape = route(pin, "pm", "run-readiness", "reshape", {"write-outline": 1})
    assert (reshape.node, reshape.round) == ("write-outline", 2)
    promoted = route(pin, "pm", "write-prd", "promoted", {"write-prd": 3})
    assert (promoted.kind, promoted.node) == (RouteKindType.AUTHORISE, "prd-pr-action")
    opened = route(pin, "pm", "prd-pr-action", "pass", {"prd-pr-action": 1})
    assert (opened.kind, opened.node) == (RouteKindType.HOLD_AT_GATE, "prd")


@pytest.mark.req("RTE-03")
def test_stop_closes_the_lane_and_a_loop_at_its_cap_escalates(pin: Pin) -> None:
    stopped = route(pin, "pm", "write-outline", "needs-input", {"write-outline": 1})
    assert (stopped.kind, stopped.node) == (RouteKindType.CLOSE_LANE, "stop")
    capped = route(pin, "pm", "run-readiness", "needs-input", {"run-readiness": 5})
    assert (capped.kind, capped.node) == (RouteKindType.ESCALATE, "run-readiness")
    below = route(pin, "pm", "run-readiness", "needs-input", {"run-readiness": 4})
    assert (below.kind, below.round) == (RouteKindType.OPEN_STEP, 5)


@pytest.mark.req("RTE-03")
def test_an_outcome_the_pin_does_not_define_is_refused(pin: Pin) -> None:
    with pytest.raises(PinRouteError):
        route(pin, "pm", "write-outline", "promoted", {})
    with pytest.raises(PinRouteError):
        route(pin, "pm", "no-such-node", "pass", {})
