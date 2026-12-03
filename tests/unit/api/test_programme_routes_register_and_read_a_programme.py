"""Registering a programme and reading its enrolment are two routes under /api/v1."""

import pytest
from fastapi.routing import APIRoute

from src.app import create_app

pytestmark = pytest.mark.req("REQ-05")


def test_programmes_are_registered_by_post_and_read_by_get() -> None:
    routes = {
        (method, route.path)
        for route in create_app().routes
        if isinstance(route, APIRoute)
        for method in (route.methods or set())
    }
    assert ("POST", "/api/v1/programmes") in routes
    assert ("GET", "/api/v1/programmes/{programme}") in routes
