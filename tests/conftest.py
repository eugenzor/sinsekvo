"""Shared pytest configuration."""

pytest_plugins = [
    "tests.fixtures.fake",
    "tests.fixtures.repos",
    "tests.fixtures.real",
    "tests.fixtures.bundles",
    "tests.fixtures.host",
    "tests.fixtures.distributions",
]
