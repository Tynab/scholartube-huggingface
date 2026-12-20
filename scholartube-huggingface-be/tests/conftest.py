from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

# Point the app at a throwaway SQLite file before any app module is imported,
# because settings and the engine are created at import time.
_DB_DIR = tempfile.mkdtemp(prefix="scholartube-tests-")
os.environ["SQLITE_PATH"] = str(Path(_DB_DIR) / "test.db")
os.environ["ENVIRONMENT"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-1234567890"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["AI_REQUESTS_PER_HOUR"] = "3"
os.environ["LOGIN_MAX_ATTEMPTS"] = "3"
# Every test client request comes from the same address.
os.environ["REGISTER_MAX_PER_HOUR"] = "10000"
# CI also runs the suite against PostgreSQL by setting TEST_DATABASE_URL.
if os.environ.get("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
else:
    os.environ.pop("DATABASE_URL", None)
for name in ("DB_HOST", "DB_USER", "DB_PASSWORD", "DB_DATABASE", "HF_TOKEN", "HF_ALLOWED_MODELS", "YOUTUBE_PROXY_URL"):
    os.environ.pop(name, None)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.seed import DEMO_PASSWORD  # noqa: E402


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def register(client: TestClient, name: str = "Test Student", password: str = "Password123") -> dict:
    email = f"user-{uuid.uuid4().hex[:10]}@learners.io"
    response = client.post("/api/auth/register", json={"name": name, "email": email, "password": password})
    assert response.status_code == 201, response.text
    return response.json()


def auth_headers(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['access_token']}"}


@pytest.fixture()
def student(client: TestClient) -> dict:
    return login(client, "student@scholartube.edu")


@pytest.fixture()
def admin(client: TestClient) -> dict:
    return login(client, "admin@scholartube.edu")


@pytest.fixture()
def instructor(client: TestClient) -> dict:
    return login(client, "khoa.pham@scholartube.edu")


@pytest.fixture()
def fresh_student(client: TestClient) -> dict:
    """A new student with no enrollments, so tests do not depend on each other."""
    return register(client)
