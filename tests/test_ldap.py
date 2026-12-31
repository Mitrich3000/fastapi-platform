"""Проверка LDAP-входа на имитации каталога.

Настоящего LDAP-сервера в тестах нет: классы Connection и Server из ldap3
заменяются фейками, которые ведут себя как каталог с двумя пользователями.
Логика auth/ldap.py (bind сервисной учёткой, поиск, bind пользователя)
при этом выполняется настоящая.
"""
import pytest
from ldap3.core.exceptions import LDAPBindError, LDAPSocketOpenError

import auth.main as auth
from auth.ldap import LdapAuth, LdapSettings, LdapUnavailable, check_login

SERVICE_DN = "CN=svc-platform,OU=Service,DC=corp"
USERS = {
    "CN=Ivan Petrov,OU=People,DC=corp": {
        "login": "ivan", "password": "secret123",
        "attrs": {"displayName": ["Иван Петров"], "mail": ["ivan@corp.local"],
                  "memberOf": ["CN=it-admins,OU=Groups,DC=corp", "CN=all,OU=Groups,DC=corp"]},
    },
    "CN=Empty Name,OU=People,DC=corp": {"login": "nobody", "password": "pw", "attrs": {}},
}


class FakeEntry:
    def __init__(self, dn, attrs):
        self.entry_dn = dn
        self.entry_attributes_as_dict = attrs


class FakeServer:
    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs


class FakeConnection:
    """Минимальная имитация ldap3.Connection: bind при входе в with, поиск, выход."""
    instances: list["FakeConnection"] = []
    service_down = False
    filter_seen: list[str] = []

    def __init__(self, server, user=None, password=None, auto_bind=False, raise_exceptions=False, receive_timeout=None):
        self.user, self.password = user, password
        self.bound = False
        self.entries = []
        FakeConnection.instances.append(self)

    def __enter__(self):
        if self.user == SERVICE_DN:
            if FakeConnection.service_down:
                raise LDAPSocketOpenError("connect failed")
            self.bound = True
            return self
        record = USERS.get(self.user)
        if record is None or self.password != record["password"]:
            raise LDAPBindError("invalid credentials")
        self.bound = True
        return self

    def __exit__(self, *exc):
        self.bound = False
        return False

    def search(self, search_base, search_filter, attributes):
        FakeConnection.filter_seen.append(search_filter)
        login = search_filter.removeprefix("(sAMAccountName=").removesuffix(")")
        for dn, record in USERS.items():
            if record["login"] == login:
                self.entries = [FakeEntry(dn, record["attrs"])]
                return True
        self.entries = []
        return False


@pytest.fixture
def settings():
    s = LdapSettings()
    s.url, s.base_dn, s.bind_dn, s.bind_password = "ldap://ldap.corp.local", "DC=corp", SERVICE_DN, "svc-pw"
    s.group_map = {"it-admins": "admins", "all": "users"}
    return s


@pytest.fixture
def fake_ldap(monkeypatch, settings):
    import auth.ldap as ldap_mod
    FakeConnection.instances = []
    FakeConnection.service_down = False
    FakeConnection.filter_seen = []
    monkeypatch.setattr(ldap_mod, "Connection", FakeConnection)
    monkeypatch.setattr(ldap_mod, "Server", FakeServer)
    return ldap_mod


def new_auth(monkeypatch, fake_ldap, settings):
    """Переключает сервис auth в LDAP-режим с фейковым каталогом."""
    monkeypatch.setattr(auth, "AUTH_MODE", "ldap")
    monkeypatch.setattr(auth, "_ldap", fake_ldap.LdapAuth(settings))
    auth.reset_login_fails()
    return __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(auth.app)


def test_success_returns_profile(fake_ldap, settings):
    info = fake_ldap.LdapAuth(settings).authenticate("ivan", "secret123")
    assert info == {"username": "ivan", "display_name": "Иван Петров", "email": "ivan@corp.local",
                    "ldap_groups": ["CN=it-admins,OU=Groups,DC=corp", "CN=all,OU=Groups,DC=corp"]}
    # два подключения: сервисная учётка (поиск) и сам пользователь (проверка пароля)
    assert [c.user for c in FakeConnection.instances] == [SERVICE_DN, "CN=Ivan Petrov,OU=People,DC=corp"]


def test_wrong_password_and_unknown_user(fake_ldap, settings):
    ldap = fake_ldap.LdapAuth(settings)
    assert ldap.authenticate("ivan", "wrong") is None
    assert ldap.authenticate("ghost", "whatever") is None
    # для неизвестного пользователя bind от его имени не выполнялся
    assert len(FakeConnection.instances) == 3


@pytest.mark.parametrize("password", ["", None])
def test_empty_password_rejected_without_ldap(fake_ldap, settings, password):
    assert fake_ldap.LdapAuth(settings).authenticate("ivan", password) is None
    assert FakeConnection.instances == []  # пустой пароль не должен доходить до bind


def test_directory_down_is_not_a_wrong_password(fake_ldap, settings):
    FakeConnection.service_down = True
    with pytest.raises(LdapUnavailable):
        fake_ldap.LdapAuth(settings).authenticate("ivan", "secret123")


def test_login_is_escaped_in_filter(fake_ldap, settings):
    fake_ldap.LdapAuth(settings).authenticate("ivan)(|(uid=*", "x")
    # скобки и звёздочка из логина заменены escape-последовательностями — инъекция в фильтр невозможна
    assert FakeConnection.filter_seen == ["(sAMAccountName=ivan\\29\\28|\\28uid=\\2a)"]


def test_local_groups_mapping(fake_ldap, settings):
    ldap = fake_ldap.LdapAuth(settings)
    groups = ["CN=IT-Admins,OU=Groups,DC=corp", "CN=others,OU=Groups,DC=corp", "all"]
    assert ldap.local_groups(groups) == ["admins", "users"]  # по CN без учёта регистра и по точному имени


def test_http_login_provisions_user_and_groups(monkeypatch, fake_ldap, settings):
    client = new_auth(monkeypatch, fake_ldap, settings)
    with auth.SessionLocal() as s:
        assert s.scalar(auth.select(auth.User).where(auth.User.username == "ivan")).source == "local"
    r = client.post("/login", json={"username": "ivan", "password": "secret123"})
    assert r.status_code == 200, r.text
    assert r.json()["display_name"] == "Иван Петров"
    perms = client.get("/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()["user"]
    assert sorted(perms["groups"]) == ["admins", "users"]  # перенесены из LDAP через LDAP_GROUP_MAP
    assert "admin.panel" in perms["perms"]
    with auth.SessionLocal() as s:
        u = s.scalar(auth.select(auth.User).where(auth.User.username == "ivan"))
        assert (u.source, u.email) == ("ldap", "ivan@corp.local")
        assert u.password_hash == ""  # пароль из LDAP в базе не хранится
        uid = u.id
    # повторный вход обновляет запись, а не создаёт вторую
    assert client.post("/login", json={"username": "ivan", "password": "secret123"}).status_code == 200
    with auth.SessionLocal() as s:
        assert len(s.scalars(auth.select(auth.User).where(auth.User.username == "ivan")).unique().all()) == 1
    # группы, назначенные в админке, при повторном входе сохраняются
    with auth.SessionLocal() as s:
        g = auth.Group(name="readers")
        s.add(g)
        s.commit()
        u = s.get(auth.User, uid)
        u.groups.append(g)
        s.commit()
    client.post("/login", json={"username": "ivan", "password": "secret123"})
    with auth.SessionLocal() as s:
        assert "readers" in [g.name for g in s.get(auth.User, uid).groups]


def test_http_login_wrong_password_401_and_throttle(monkeypatch, fake_ldap, settings):
    client = new_auth(monkeypatch, fake_ldap, settings)
    assert client.post("/login", json={"username": "ivan", "password": "bad"}).status_code == 401
    for _ in range(4):
        client.post("/login", json={"username": "ivan", "password": "bad"})
    assert client.post("/login", json={"username": "ivan", "password": "secret123"}).status_code == 429


def test_http_login_directory_down_503(monkeypatch, fake_ldap, settings):
    client = new_auth(monkeypatch, fake_ldap, settings)
    FakeConnection.service_down = True
    r = client.post("/login", json={"username": "ivan", "password": "secret123"})
    assert r.status_code == 503
    # сбой каталога не считается неверным паролем и не расходует лимит попыток
    FakeConnection.service_down = False
    assert client.post("/login", json={"username": "ivan", "password": "secret123"}).status_code == 200


def test_ldap_mode_requires_settings(monkeypatch, fake_ldap):
    monkeypatch.setattr(auth, "AUTH_MODE", "ldap")
    monkeypatch.setattr(auth, "_ldap", fake_ldap.LdapAuth(LdapSettings()))
    auth.reset_login_fails()
    client = __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(auth.app)
    assert client.post("/login", json={"username": "ivan", "password": "secret123"}).status_code == 503


def test_local_mode_rejects_hash_of_ldap_user():
    with auth.SessionLocal() as s:
        u = auth.User(username="ldap-only", source="ldap", password_hash=auth.hash_pw("x"))
        s.add(u)
        s.commit()
    assert auth._authenticate("ldap-only", "x") is None


@pytest.mark.parametrize("login", ["", "a\nb", "x" * 300, "a\x00b"])
def test_check_login_rejects_bad_input(login):
    assert check_login(login)
