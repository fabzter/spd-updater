"""Shared test fixtures."""

import pytest


@pytest.fixture
def mock_github_api(httpx_mock):
    """Mock GitHub API responses for integration tests."""
    # This is used by CLI integration tests
    pass
