"""
Pytest configuration and fixtures for Yul-to-Venom validation tests.
"""

import pytest
from pathlib import Path

from test_validation.runners.yul_transpiler import YulTranspiler
from test_validation.validators.execution_validator import ExecutionValidator


@pytest.fixture(scope="session")
def yul_transpiler():
    """Provide YulTranspiler instance."""
    return YulTranspiler()


@pytest.fixture(scope="session")
def execution_validator():
    """Provide ExecutionValidator instance."""
    return ExecutionValidator()


@pytest.fixture(scope="session")
def fixtures_dir():
    """Provide path to fixtures directory."""
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def simple_yul():
    """Provide simple Yul code for testing."""
    return """
    object "Test" {
        code {
            mstore(0, 42)
            return(0, 32)
        }
    }
    """


@pytest.fixture
def simple_yul_file(fixtures_dir):
    """Provide path to simple Yul fixture."""
    yul_file = fixtures_dir / "yul" / "simple_storage.yul"
    if not yul_file.exists():
        pytest.skip(f"Yul fixture not found: {yul_file}")
    return yul_file
