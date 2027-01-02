"""Приложение «Балансировщики»: таблица cmdb.net_f5_publications и мягкое удаление."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import apps.f5.app as f5


def token(*perms):
    from shared.security import issue_token
    return {"Authorization": f"Bearer {issue_token(1, 'admin', ['admins'], list(perms))}"}


@pytest.fixture
def client():
    f5.init_db()
    with f5.SessionLocal() as s:  # каждый тест начинает с чистой таблицы
        s.execute(f5.Publication.__table__.delete())
        s.commit()
    app = FastAPI()
    f5.F5App(port=8003).mount(app)
    return TestClient(app)


ROW = {"net_device_id": 205, "fqdn": "shop.corp.local", "gtm_pool": "pool_shop", "ltm_vs": "/Common/shop_vs",
       "total_connections": 12, "role": "ACTIVE"}
BASE = "/api/f5/publications"


def test_rbac(client):
    assert client.get(BASE).status_code == 401
    assert client.get(BASE, headers=token("f5.edit")).status_code == 403
    assert client.get(BASE, headers=token("f5.view")).status_code == 200


def test_seed_shape(client):
    with f5.SessionLocal() as s:
        s.execute(f5.Publication.__table__.delete())
        s.commit()
    f5.init_db()
    rows = client.get(BASE, headers=token("f5.view")).json()
    assert len(rows) == 4
    assert set(rows[0]) == {"id", "net_device_id", "fqdn", "gtm_pool", "ltm_vs", "total_connections", "role",
                            "created_at", "updated_at", "deleted_at"}
    assert all(r["id"] for r in rows) and rows[0]["role"] in ("ACTIVE", "STANDBY")


def test_create_conflict_and_restore(client):
    h = token("f5.view", "f5.edit")
    r = client.post(BASE, json=ROW, headers=h)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["deleted_at"] is None and r.json()["total_connections"] == 12
    # дубль по (устройство, fqdn, виртуальный сервер) → 409
    other = {**ROW, "gtm_pool": "another_pool"}
    assert client.post(BASE, json=other, headers=h).status_code == 409
    # то же fqdn, другой виртуальный сервер — это другая запись
    assert client.post(BASE, json={**ROW, "ltm_vs": "/Common/shop_https"}, headers=h).status_code == 201
    # удаление мягкое: запись исчезает из списка, но остаётся в базе
    assert client.delete(f"{BASE}/{rid}", headers=h).json() == {"ok": True}
    assert rid not in {r["id"] for r in client.get(BASE, headers=h).json()}
    gone = [r for r in client.get(BASE, params={"include_deleted": True}, headers=h).json() if r["id"] == rid]
    assert len(gone) == 1 and gone[0]["deleted_at"]
    # повторное создание с тем же ключом восстанавливает запись
    again = client.post(BASE, json={**ROW, "total_connections": 99}, headers=h)
    assert again.status_code == 201 and again.json()["id"] == rid and again.json()["total_connections"] == 99
    assert again.json()["deleted_at"] is None
    # восстановление отдельным действием
    client.delete(f"{BASE}/{rid}", headers=h)
    assert client.post(f"{BASE}/{rid}/restore", headers=h).json()["deleted_at"] is None
    assert client.post(f"{BASE}/{rid}/restore", headers=h).status_code == 404


def test_update_rules(client):
    h = token("f5.view", "f5.edit")
    rid = client.post(BASE, json=ROW, headers=h).json()["id"]
    r = client.put(f"{BASE}/{rid}", json={**ROW, "total_connections": 55, "gtm_pool": "pool_new", "role": "STANDBY"}, headers=h)
    assert r.status_code == 200 and r.json()["total_connections"] == 55 and r.json()["role"] == "STANDBY"
    assert r.json()["updated_at"]
    # ключевые поля менять нельзя
    r = client.put(f"{BASE}/{rid}", json={**ROW, "fqdn": "other.corp.local"}, headers=h)
    assert r.status_code == 422
    # чужой id
    assert client.put(f"{BASE}/bm90LWFuLWlk", json=ROW, headers=h).status_code == 404
    assert client.get(f"{BASE}/bm90LWFuLWlk", headers=h).status_code == 404


@pytest.mark.parametrize("patch", [
    {"net_device_id": 0}, {"fqdn": ""}, {"ltm_vs": " "}, {"total_connections": -1}, {"role": "UNKNOWN"},
])
def test_validation(client, patch):
    r = client.post(BASE, json={**ROW, **patch}, headers=token("f5.edit"))
    assert r.status_code in (404, 422), r.text


def test_deleted_rows_hidden_for_readers(client):
    h = token("f5.view", "f5.edit")
    rid = client.post(BASE, json=ROW, headers=h).json()["id"]
    client.delete(f"{BASE}/{rid}", headers=h)
    reader = token("f5.view")
    assert rid not in {r["id"] for r in client.get(BASE, headers=reader).json()}
    assert rid in {r["id"] for r in client.get(BASE, params={"include_deleted": "true"}, headers=reader).json()}
