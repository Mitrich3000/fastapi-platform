"""Сквозная проверка на настоящем PostgreSQL (пропускается, если он не установлен).

Каждый сервис запускается отдельным процессом с DATABASE_URL — так же, как в
продакшене, — и проверяется через HTTP. Для теста нужен пакет pgserver
(встроенный PostgreSQL, без установки системы):

    pip install pgserver
    pytest tests/test_postgres.py
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

pytest.importorskip("pgserver", reason="нужен пакет pgserver (pip install pgserver)")
import pgserver  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SECRET = "postgres-test-secret-0123456789abcdef"
INTERNAL = "postgres-test-internal"
USERS = {"admin": "admin123", "ivan": "ivan123"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_health(port: int, proc: subprocess.Popen, timeout: float = 30) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"сервис упал на старте, код {proc.returncode}")
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.3)
    raise RuntimeError("сервис не ответил на /health")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("pgdata")
    server = pgserver.get_server(data_dir)
    for name in ("platform_auth_test", "platform_docs_test"):
        exists = server.psql(f"SELECT 1 FROM pg_database WHERE datname = '{name}'")
        if "(0 rows)" in exists:
            server.psql(f"CREATE DATABASE {name}")
    yield server
    server.cleanup()


def uri(server, db: str) -> str:
    base = server.get_uri()
    return f"postgresql+psycopg://postgres:@/{db}" + base[base.index("?"):]


def start(server, target: str, db: str, factory: bool = False) -> tuple[subprocess.Popen, int]:
    port = free_port()
    env = {
        **{k: v for k, v in os.environ.items() if k != "DATABASE_URL"},
        "DATABASE_URL": uri(server, db),
        "AUTH_JWT_SECRET": SECRET,
        "INTERNAL_TOKEN": INTERNAL,
        "AUTH_MODE": "local",
        "PYTHONUNBUFFERED": "1",
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", target, *(["--factory"] if factory else []),
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        wait_health(port, proc)
    except Exception:
        proc.kill()
        raise
    return proc, port


@pytest.fixture(scope="module")
def auth(pg):
    proc, port = start(pg, "auth.main:app", "platform_auth_test")
    yield f"http://127.0.0.1:{port}"
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="module")
def docs(pg, auth):
    proc, port = start(pg, "apps.docs.main:create_app", "platform_docs_test", factory=True)
    # Приложение объявляет права в auth при старте (обычно — через heartbeat в shared.baseapp).
    # Здесь gateway недоступен, поэтому объявляем права напрямую тем же запросом.
    r = httpx.post(f"{auth}/internal/permissions", headers={"X-Internal-Token": INTERNAL}, json=[
        {"code": "docs.view", "title": "Просмотр: Документы"},
        {"code": "docs.edit", "title": "Редактирование: Документы"},
    ])
    assert r.status_code == 200, r.text
    yield f"http://127.0.0.1:{port}"
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="module")
def admin_headers(auth, docs):  # после docs: права должны быть объявлены до входа (они зашиты в токен)
    r = httpx.post(f"{auth}/login", json={"username": "admin", "password": USERS["admin"]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_auth_login_and_admin_on_postgres(auth, admin_headers):
    r = httpx.get(f"{auth}/admin/users", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert {u["username"] for u in r.json()["users"]} == set(USERS)
    r = httpx.post(f"{auth}/login", json={"username": "ivan", "password": "bad"})
    assert r.status_code == 401


def test_docs_crud_on_postgres(docs, admin_headers):
    r = httpx.get(f"{docs}/api/docs/items", headers=admin_headers)
    assert r.status_code == 200 and len(r.json()) == 2  # демо-записи созданы в Postgres
    created = httpx.post(f"{docs}/api/docs/items", json={"title": "Из Postgres", "status": "draft"}, headers=admin_headers)
    assert created.status_code == 201
    item_id = created.json()["id"]
    assert httpx.get(f"{docs}/api/docs/items/{item_id}", headers=admin_headers).json()["title"] == "Из Postgres"
    r = httpx.delete(f"{docs}/api/docs/items/{item_id}", headers=admin_headers)
    assert r.json() == {"ok": True}
    assert httpx.get(f"{docs}/api/docs/items/{item_id}", headers=admin_headers).status_code == 404


def test_data_is_really_in_postgres(docs, admin_headers, pg):
    httpx.post(f"{docs}/api/docs/items", json={"title": "Проверка SQL"}, headers=admin_headers)
    from sqlalchemy import create_engine, text
    engine = create_engine(uri(pg, "platform_docs_test"))
    with engine.connect() as conn:
        titles = [r[0] for r in conn.execute(text("SELECT title FROM documents ORDER BY id"))]
    engine.dispose()
    assert "Проверка SQL" in titles
