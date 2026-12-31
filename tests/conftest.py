"""Общие фикстуры: изолированные БД и заранее заданные секреты."""
import os
import tempfile

import pytest

# Приложения создают SQLite-файлы относительно текущей папки — уводим их во временную.
_TMP = tempfile.mkdtemp(prefix="platform-tests-")
os.chdir(_TMP)
os.environ.pop("DATABASE_URL", None)  # посторонняя переменная окружения не должна влиять на тесты
os.environ["AUTH_DB"] = f"{_TMP}/auth.db"
os.environ["INTERNAL_TOKEN"] = "test-internal-token"
os.environ["AUTH_JWT_SECRET"] = "test-jwt-secret"

from fastapi.testclient import TestClient  # noqa: E402

import auth.main as auth  # noqa: E402
import gateway.main as gateway  # noqa: E402
from shared.security import issue_token  # noqa: E402


@pytest.fixture
def client_factory():
    def make(app):
        return TestClient(app, raise_server_exceptions=True)
    return make


@pytest.fixture
def auth_client():
    auth.reset_login_fails()
    return TestClient(auth.app)


@pytest.fixture
def admin_token():
    # admin и ivan созданы сидом (auth.main.seed) с id 1 и 2
    return issue_token(1, "admin", ["admins"], ["admin.panel", "docs.view", "docs.edit"])


@pytest.fixture
def reader_token():
    return issue_token(2, "ivan", ["users"], ["docs.view"])
