"""Always use an isolated test DB and temporary storage, never the application's .env."""
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

_tmp = tempfile.TemporaryDirectory(prefix="gocase-api-tests-")
backend = Path(__file__).resolve().parents[1]
test_url = os.environ.get("GOCASE_TEST_DATABASE_URL")
if test_url:
    url = make_url(test_url)
    if url.drivername != "postgresql+asyncpg" or url.database != "gocase_test":
        raise RuntimeError("Tests require a separate PostgreSQL database named gocase_test")
    os.environ["DATABASE_URL"] = test_url
else:
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(Path(_tmp.name) / 'tests.db').as_posix()}"
os.environ["JWT_SECRET"] = secrets.token_hex(32)
os.environ["JWT_REFRESH_SECRET"] = secrets.token_hex(32)
os.environ["TRASH_RETENTION_DAYS"] = "30"
os.environ["FILE_STORAGE_DIR"] = str(Path(_tmp.name) / "uploads")
sys.path.insert(0, str(backend))

if test_url:
    cfg = str(backend.parent / "database" / "alembic.ini")
    for args in (["upgrade", "head"], ["check"]):
        subprocess.run([sys.executable, "-m", "alembic", "-c", cfg, *args], check=True, cwd=backend)

from fastapi.testclient import TestClient
from main import app


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def cleanup():
    yield
    _tmp.cleanup()
