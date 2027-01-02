"""Старая база, созданная предыдущей версией кода, должна дополняться новыми колонками.

Сценарий из отчёта об ошибке: в auth.db нет колонок users.email и users.source,
после обновления кода сервис падал при старте с "no such column: users.email".
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from shared.db import add_missing_columns

ROOT = Path(__file__).resolve().parents[1]

# схема users из версии до LDAP/Postgres
OLD_AUTH_SCHEMA = """
CREATE TABLE users (
    id INTEGER NOT NULL PRIMARY KEY,
    username VARCHAR(64) NOT NULL UNIQUE,
    password_hash VARCHAR(128) NOT NULL,
    display_name VARCHAR(128)
);
CREATE TABLE groups (id INTEGER NOT NULL PRIMARY KEY, name VARCHAR(64) NOT NULL UNIQUE);
CREATE TABLE permissions (id INTEGER NOT NULL PRIMARY KEY, code VARCHAR(64) NOT NULL UNIQUE, title VARCHAR(128), app VARCHAR(64));
CREATE TABLE user_groups (user_id INTEGER NOT NULL, group_id INTEGER NOT NULL, PRIMARY KEY (user_id, group_id));
CREATE TABLE group_permissions (group_id INTEGER NOT NULL, permission_id INTEGER NOT NULL, PRIMARY KEY (group_id, permission_id));
"""


def make_old_db(path: Path) -> None:
    import auth.main as auth  # хеш в формате, который умеет проверять текущий код
    con = sqlite3.connect(path)
    con.executescript(OLD_AUTH_SCHEMA)
    con.execute("INSERT INTO users (id, username, password_hash, display_name) VALUES (1, 'admin', ?, 'Администратор')",
                (auth.hash_pw("admin123"),))
    con.execute("INSERT INTO users (id, username, password_hash, display_name) VALUES (2, 'ivan', ?, 'Иван Петров')",
                (auth.hash_pw("ivan123"),))
    con.execute("INSERT INTO groups (id, name) VALUES (1, 'admins'), (2, 'users')")
    con.execute("INSERT INTO user_groups VALUES (1, 1), (2, 2)")
    con.execute("INSERT INTO permissions (id, code, title, app) VALUES (1, 'admin.panel', 'Админка', 'admin')")
    con.execute("INSERT INTO group_permissions VALUES (1, 1)")
    con.commit()
    con.close()


def test_add_missing_columns_upgrades_old_schema(tmp_path):
    db = tmp_path / "old.db"
    make_old_db(db)
    import auth.main as auth
    engine = create_engine(f"sqlite:///{db}")
    added = add_missing_columns(engine, auth.Base.metadata)
    assert sorted(added) == ["users.email", "users.source"]
    columns = {c["name"] for c in inspect(engine).get_columns("users")}
    assert {"email", "source"} <= columns
    # данные старой базы сохранены, новые колонки заполнены
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT username, email, source FROM users ORDER BY id")).all()
    assert [r[0] for r in rows] == ["admin", "ivan"]
    assert all(r[1] == "" and r[2] == "local" for r in rows)
    # повторный запуск ничего не меняет и не падает
    assert add_missing_columns(engine, auth.Base.metadata) == []
    engine.dispose()


def test_add_missing_columns_is_noop_for_fresh_database(tmp_path):
    import apps.nets.app as docs
    engine = create_engine(f"sqlite:///{tmp_path / 'new.db'}")
    docs.Base.metadata.create_all(engine)
    assert add_missing_columns(engine, docs.Base.metadata) == []
    engine.dispose()


def test_auth_starts_with_old_db_and_keeps_users(tmp_path):
    """Точный сценарий отчёта: uvicorn импортирует auth.main при старой auth.db."""
    db = tmp_path / "auth.db"
    make_old_db(db)
    env = {**os.environ, "AUTH_DB": str(db), "AUTH_JWT_SECRET": "upgrade-test-secret-0123456789abcdef",
           "INTERNAL_TOKEN": "t"}
    env.pop("DATABASE_URL", None)
    r = subprocess.run([sys.executable, "-c", "import auth.main; print('imported')"],
                       cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    assert "imported" in r.stdout
    assert "users.email, users.source" in r.stderr or "users.source, users.email" in r.stderr

    # запись admin пережила обновление: вход и админка работают (в отдельном процессе,
    # потому что движок auth привязывается к файлу базы при импорте)
    check = """
import httpx
from fastapi.testclient import TestClient
import auth.main as auth
client = TestClient(auth.app)
r = client.post("/login", json={"username": "admin", "password": "admin123"})
assert r.status_code == 200, r.text
token = r.json()["access_token"]
users = client.get("/admin/users", headers={"Authorization": f"Bearer {token}"}).json()["users"]
assert [u["username"] for u in users] == ["admin", "ivan"], users
assert all(u["source"] == "local" for u in users)
print("ok")
"""
    r = subprocess.run([sys.executable, "-c", check], cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    assert "ok" in r.stdout
