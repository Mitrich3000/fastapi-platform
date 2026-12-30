import auth.main as auth

INTERNAL = {"X-Internal-Token": "test-internal-token"}
LOGIN = {"username": "admin", "password": "admin123"}


def test_health(auth_client):
    assert auth_client.get("/health").json() == {"status": "ok", "app": "auth"}


def test_login_ok_and_me(auth_client):
    r = auth_client.post("/login", json=LOGIN)
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = auth_client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["sub"] == "admin"
    assert "admin.panel" in me.json()["user"]["perms"]


def test_login_wrong_password(auth_client):
    assert auth_client.post("/login", json={"username": "admin", "password": "nope"}).status_code == 401


def test_login_throttled_after_5_fails(auth_client):
    for _ in range(5):
        assert auth_client.post("/login", json={"username": "ivan", "password": "x"}).status_code == 401
    r = auth_client.post("/login", json={"username": "ivan", "password": "x"})
    assert r.status_code == 429


def test_me_requires_token(auth_client):
    assert auth_client.get("/me").status_code == 401
    bad = auth_client.get("/me", headers={"Authorization": "Bearer not-a-token"})
    assert bad.status_code == 401


def test_internal_permissions_requires_token(auth_client):
    body = [{"code": "x.view", "title": "X"}]
    assert auth_client.post("/internal/permissions", json=body).status_code == 403
    assert auth_client.post("/internal/permissions", json=body, headers={"X-Internal-Token": "wrong"}).status_code == 403
    assert auth_client.post("/internal/permissions", json=body, headers=INTERNAL).status_code == 200
    # повторная регистрация того же права не создаёт дубликат
    assert auth_client.post("/internal/permissions", json=body, headers=INTERNAL).status_code == 200
    with auth.SessionLocal() as s:
        assert len(s.scalars(auth.select(auth.Permission).where(auth.Permission.code == "x.view")).all()) == 1


def test_admin_endpoints_rbac(auth_client, admin_token, reader_token):
    adm = {"Authorization": f"Bearer {admin_token}"}
    rd = {"Authorization": f"Bearer {reader_token}"}
    assert auth_client.get("/admin/groups").status_code == 401
    assert auth_client.get("/admin/groups", headers=rd).status_code == 403
    assert auth_client.get("/admin/groups", headers=adm).status_code == 200


def test_set_user_groups_rejects_unknown(auth_client, admin_token):
    adm = {"Authorization": f"Bearer {admin_token}"}
    r = auth_client.put("/admin/users/2/groups", json={"groups": ["users", "ghost"]}, headers=adm)
    assert r.status_code == 400
    assert "ghost" in r.json()["detail"]
    r = auth_client.put("/admin/users/2/groups", json={"groups": ["users"]}, headers=adm)
    assert r.status_code == 200 and r.json()["groups"] == ["users"]


def test_token_signed_with_other_secret_rejected(auth_client):
    import jwt
    forged = jwt.encode({"sub": "admin", "uid": 1, "perms": ["admin.panel"], "exp": 9999999999, "iat": 1}, "wrong-secret", algorithm="HS256")
    assert auth_client.get("/admin/groups", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_seed_creates_demo_users():
    with auth.SessionLocal() as s:
        assert {u.username for u in s.scalars(auth.select(auth.User)).unique().all()} >= {"admin", "ivan"}
