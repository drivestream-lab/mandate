"""Smoke test for the greenfield tree: the package imports."""

import importlib


def test_the_package_imports() -> None:
    assert importlib.import_module("src").__name__ == "src"
