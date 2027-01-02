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
from sqlalchemy import text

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
    for name in ("platform_auth_test", "platform_f5_test"):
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


# Таблица создаётся DDL из задачи: приложение должно работать с ней как есть, не пересоздавая.
TABLE_DDL = """
CREATE TABLE IF NOT EXISTS cmdb.net_f5_publications (
    net_device_id int4 NOT NULL,
    fqdn varchar NOT NULL,
    gtm_pool varchar NOT NULL,
    ltm_vs varchar NOT NULL,
    total_connections numeric NOT NULL,
    created_at timestamp DEFAULT CURRENT_TIMESTAMP NULL,
    updated_at timestamp NULL,
    deleted_at timestamp NULL,
    "role" cmdb.role_type DEFAULT 'STANDBY'::cmdb.role_type NULL,
    CONSTRAINT net_f5_publications_unique UNIQUE (net_device_id, fqdn, ltm_vs)
)
"""
INDEX_DDL = """
CREATE INDEX IF NOT EXISTS idx_net_f5_publications_not_deleted
    ON cmdb.net_f5_publications USING btree (net_device_id) WHERE (deleted_at IS NULL)
"""


def f5_engine(pg):
    from sqlalchemy import create_engine
    return create_engine(uri(pg, "platform_f5_test"))


@pytest.fixture(scope="module")
def f5(pg, auth):
    engine = f5_engine(pg)
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS cmdb"))
        conn.execute(text("CREATE TYPE cmdb.role_type AS ENUM ('ACTIVE', 'STANDBY')"))
        conn.execute(text(TABLE_DDL))
        conn.execute(text(INDEX_DDL))
    engine.dispose()
    proc, port = start(pg, "apps.f5.main:create_app", "platform_f5_test", factory=True)
    # Приложение объявляет права в auth при старте (обычно — через heartbeat в shared.baseapp).
    # Здесь gateway недоступен, поэтому объявляем права напрямую тем же запросом.
    r = httpx.post(f"{auth}/internal/permissions", headers={"X-Internal-Token": INTERNAL}, json=[
        {"code": "f5.view", "title": "Просмотр: Балансировщики"},
        {"code": "f5.edit", "title": "Редактирование: Балансировщики"},
    ])
    assert r.status_code == 200, r.text
    yield f"http://127.0.0.1:{port}"
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="module")
def admin_headers(auth, f5):  # после f5: права должны быть объявлены до входа (они зашиты в токен)
    r = httpx.post(f"{auth}/login", json={"username": "admin", "password": USERS["admin"]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_auth_login_and_admin_on_postgres(auth, admin_headers):
    r = httpx.get(f"{auth}/admin/users", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert {u["username"] for u in r.json()["users"]} == set(USERS)
    r = httpx.post(f"{auth}/login", json={"username": "ivan", "password": "bad"})
    assert r.status_code == 401


def test_f5_on_customers_postgres_table(f5, admin_headers, pg):
    from sqlalchemy import text
    base = f"{f5}/api/f5/publications"
    h = admin_headers
    engine = f5_engine(pg)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM cmdb.net_f5_publications"))
    # в Postgres демо-записи не создаются: таблица принадлежит заказчику
    assert httpx.get(base, headers=h).json() == []
    row = {"net_device_id": 7, "fqdn": "pg.corp.local", "gtm_pool": "pool_pg", "ltm_vs": "/Common/pg_vs",
           "total_connections": 15, "role": "ACTIVE"}
    created = httpx.post(base, json=row, headers=h)
    assert created.status_code == 201, created.text
    rid = created.json()["id"]
    assert httpx.get(f"{base}/{rid}", headers=h).json()["role"] == "ACTIVE"
    assert httpx.post(base, json=row, headers=h).status_code == 409
    assert httpx.delete(f"{base}/{rid}", headers=h).json() == {"ok": True}
    assert httpx.get(base, headers=h).json() == []
    gone = [r for r in httpx.get(base, params={"include_deleted": "true"}, headers=h).json() if r["id"] == rid]
    assert len(gone) == 1 and gone[0]["deleted_at"]
    assert httpx.post(f"{base}/{rid}/restore", headers=h).status_code == 200
    with engine.connect() as conn:
        role = conn.execute(text("SELECT role FROM cmdb.net_f5_publications")).scalar()
        deleted = conn.execute(text("SELECT deleted_at FROM cmdb.net_f5_publications")).scalar()
        fqdns = [r[0] for r in conn.execute(text("SELECT fqdn FROM cmdb.net_f5_publications"))]
    assert str(role) == "ACTIVE" and deleted is None  # тип role_type сохранился
    assert fqdns == ["pg.corp.local"]  # запись лежит именно в Postgres
    engine.dispose()
