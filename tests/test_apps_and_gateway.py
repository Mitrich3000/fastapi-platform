import httpx
import pytest
from fastapi.testclient import TestClient

import apps.nets.app as nets
import gateway.main as gateway

INTERNAL = {"X-Internal-Token": "test-internal-token"}


def app_of(module, cls, port):
    from fastapi import FastAPI
    module.init_db()
    app = FastAPI()
    cls(port=port).mount(app)
    return app


@pytest.fixture
def nets_client():
    return TestClient(app_of(nets, nets.NetsApp, 8004))


def test_nets_requires_nets_view(nets_client, admin_token, reader_token):
    rd = {"Authorization": f"Bearer {reader_token}"}
    r = nets_client.get("/api/nets/devices", headers=rd)
    assert r.status_code == 403 and "nets.view" in r.json()["detail"]
    assert nets_client.get("/api/nets/devices", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 403


def test_app_base_url_uses_port():
    import importlib
    import apps.f5.app as f5
    assert f5.F5App(port=8003).base_url == "http://127.0.0.1:8003"
    assert importlib.import_module("apps.f5.main").PORT == 8003
    assert importlib.import_module("apps.nets.main").PORT == 8004


@pytest.fixture
def gw():
    gateway.REGISTRY.clear()
    with TestClient(gateway.app) as c:  # lifespan создаёт общий http-клиент
        yield c
    gateway.REGISTRY.clear()


def test_register_requires_internal_token(gw):
    body = {"name": "docs", "base_url": "http://127.0.0.1:8003"}
    assert gw.post("/internal/register", json=body).status_code == 403
    assert gw.post("/internal/register", json=body, headers={"X-Internal-Token": "bad"}).status_code == 403
    assert gw.post("/internal/register", json=body, headers=INTERNAL).status_code == 200


@pytest.mark.parametrize("body", [
    {"name": "docs"},
    {"name": "docs", "base_url": "file:///etc/passwd"},
    {"name": "me", "base_url": "http://127.0.0.1:1"},
    {"name": "admin", "base_url": "http://127.0.0.1:1"},
])
def test_register_rejects_bad_payload(gw, body):
    assert gw.post("/internal/register", json=body, headers=INTERNAL).status_code == 400


def test_menu_filtered_by_perms(gw, admin_token, reader_token):
    manifest = {"name": "docs", "title": "Docs", "menu": [
        {"path": "/a", "permission": "f5.view", "order": 2},
        {"path": "/b", "permission": "secret.view", "order": 1},
    ]}
    gw.post("/internal/register", json={**manifest, "base_url": "http://127.0.0.1:8003"}, headers=INTERNAL)
    assert gw.get("/api/me/menu").status_code == 401
    r = gw.get("/api/me/menu", headers={"Authorization": f"Bearer {reader_token}"})
    assert [i["path"] for i in r.json()["items"]] == ["/a"]


def test_stale_entries_hidden(gw, admin_token):
    import time
    gateway.REGISTRY["docs"] = {"manifest": {"menu": []}, "base_url": "http://x", "last_seen": time.time() - gateway.MANIFEST_TTL - 1}
    gw.get("/api/me/menu", headers={"Authorization": f"Bearer {admin_token}"})
    assert "docs" not in gateway.REGISTRY


def test_proxy_forwards_and_maps_errors(gw, admin_token, monkeypatch):
    gw.post("/internal/register", json={"name": "docs", "base_url": "http://127.0.0.1:8003/"}, headers=INTERNAL)
    hdr = {"Authorization": f"Bearer {admin_token}"}

    class FakeClient:
        def __init__(self, exc=None):
            self.calls, self.exc = [], exc

        async def request(self, method, url, **kw):
            self.calls.append((method, url, kw["headers"]))
            if self.exc:
                raise self.exc
            return httpx.Response(403, json={"detail": "Нет права docs.view"})

    fake = FakeClient()
    gateway.app.state.http = fake
    r = gw.get("/api/docs/items?x=1", headers=hdr)
    assert r.status_code == 403 and r.json() == {"detail": "Нет права docs.view"}
    assert fake.calls[0][1] == "http://127.0.0.1:8003/api/docs/items?x=1"
    assert fake.calls[0][2]["authorization"].startswith("Bearer ")

    gateway.app.state.http = FakeClient(httpx.ConnectError("boom"))
    assert gw.get("/api/docs/items", headers=hdr).status_code == 502
    gateway.app.state.http = FakeClient(httpx.ReadTimeout("slow"))
    assert gw.get("/api/docs/items", headers=hdr).status_code == 504
    assert gw.get("/api/unknown/items", headers=hdr).status_code == 404


def test_registry_view_requires_admin(gw, admin_token, reader_token):
    assert gw.get("/api/admin/registry").status_code == 401
    assert gw.get("/api/admin/registry", headers={"Authorization": f"Bearer {reader_token}"}).status_code == 403
    assert gw.get("/api/admin/registry", headers={"Authorization": f"Bearer {admin_token}"}).json() == {"apps": []}
