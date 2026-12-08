"""Integration tests use a fresh, isolated SQLite file, never the project DB."""
import os
import secrets
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Set before importing the application; do not read secrets or DB from the .env.
_tmp = tempfile.TemporaryDirectory(prefix="gocase-api-tests-")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(Path(_tmp.name) / 'tests.db').as_posix()}"
os.environ["JWT_SECRET"] = secrets.token_hex(32)
os.environ["JWT_REFRESH_SECRET"] = secrets.token_hex(32)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import app


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def cleanup():
    yield
    _tmp.cleanup()
