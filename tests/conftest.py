import pytest
import os

@pytest.fixture(scope="session")
def test_env_config():
    """
    Fixture to provide test environment configuration.
    """
    return {
        "project_root": os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "test_dir": os.path.dirname(os.path.abspath(__file__))
    }
