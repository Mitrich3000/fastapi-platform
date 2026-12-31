"""Auth-сервис: вход, локальные группы и права, JWT.

Проверка пароля зависит от AUTH_MODE:

- ``local`` (демо): пароль сверяется с хешем в локальной таблице.
- ``ldap`` (продакшен): пароль проверяется bind-ом в каталоге LDAP (auth/ldap.py).
  Учётная запись создаётся в локальной базе при первом входе; группы и права
  платформа хранит у себя и назначает в админке (либо переносит из LDAP через
  LDAP_GROUP_MAP).

База auth: DATABASE_URL (Postgres) либо SQLite-файл AUTH_DB для демо.
"""
import hashlib
import hmac
import logging
import os
import threading
import time

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import Column, ForeignKey, String, Table, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from auth.ldap import LdapAuth, LdapSettings, LdapUnavailable
from shared.db import add_missing_columns, make_engine
from shared.deps import get_current_user, require_internal, require_permission
from shared.security import issue_token

logger = logging.getLogger("auth")

AUTH_MODE = os.getenv("AUTH_MODE", "local").strip().lower()  # local | ldap
DB_PATH = os.getenv("AUTH_DB", "auth.db")
engine, SessionLocal = make_engine(f"sqlite:///{DB_PATH}", app_name="auth")
_ldap = LdapAuth(LdapSettings())


class Base(DeclarativeBase):
    pass


user_group = Table(
    "user_groups", Base.metadata,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("group_id", ForeignKey("groups.id"), primary_key=True),
)

group_permission = Table(
    "group_permissions", Base.metadata,
    Column("group_id", ForeignKey("groups.id"), primary_key=True),
    Column("permission_id", ForeignKey("permissions.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256), default="")  # пусто для LDAP-пользователей
    email: Mapped[str] = mapped_column(String(256), default="")
    source: Mapped[str] = mapped_column(String(16), default="local")  # local | ldap
    display_name: Mapped[str] = mapped_column(String(128), default="")
    groups = relationship("Group", secondary=user_group, lazy="joined")


class Group(Base):
    __tablename__ = "groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    permissions = relationship("Permission", secondary=group_permission, lazy="joined")


class Permission(Base):
    __tablename__ = "permissions"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(String(128), default="")
    app: Mapped[str] = mapped_column(String(64), default="")


# ---- пароли: PBKDF2-HMAC-SHA256 с солью (без дополнительных зависимостей) ----

PBKDF2_ITERATIONS = 200_000


def hash_pw(pw: str) -> str:
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), PBKDF2_ITERATIONS).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"


def verify_pw(pw: str, stored: str) -> bool:
    try:
        algo, iterations, salt, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(iterations)).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, digest)


# ---- примитивный лимит попыток входа: LOGIN_MAX_FAILS ошибок за LOGIN_WINDOW секунд на логин ----

LOGIN_MAX_FAILS = int(os.getenv("LOGIN_MAX_FAILS", "5"))
LOGIN_WINDOW = 60
_login_fails: dict[str, list[float]] = {}
_login_lock = threading.Lock()


def _too_many_fails(key: str) -> bool:
    now = time.monotonic()
    with _login_lock:
        recent = [t for t in _login_fails.get(key, []) if now - t < LOGIN_WINDOW]
        _login_fails[key] = recent
        return len(recent) >= LOGIN_MAX_FAILS


def _record_fail(key: str) -> None:
    with _login_lock:
        _login_fails.setdefault(key, []).append(time.monotonic())


def reset_login_fails() -> None:
    with _login_lock:
        _login_fails.clear()


def provision_ldap_user(info: dict, ldap_groups: list[str]) -> int:
    """Создаёт или обновляет локальную запись пользователя, вошедшего через LDAP.

    Возвращает id пользователя. Группы, назначенные в админке, не трогаются:
    из LDAP переносятся только те, что перечислены в LDAP_GROUP_MAP.
    """
    with SessionLocal() as s:
        u = s.scalar(select(User).where(User.username == info["username"]))
        if u is None:
            u = User(username=info["username"], groups=[])
            s.add(u)
            logger.info("LDAP: новый пользователь %s", info["username"])
        u.source = "ldap"
        u.password_hash = ""  # пароль проверяет LDAP, локальный хеш больше не нужен
        if info.get("display_name"):
            u.display_name = info["display_name"]
        if info.get("email"):
            u.email = info["email"]
        for name in ldap_groups:
            g = s.scalar(select(Group).where(Group.name == name))
            if g is not None and g not in u.groups:
                u.groups.append(g)
        s.commit()
        return u.id


def seed() -> None:
    """Сид демо-данных: группы admins/users и два пользователя."""
    init_schema()


def init_schema() -> None:
    """Создаёт отсутствующие таблицы и добавляет в старые колонки из новых моделей."""
    Base.metadata.create_all(engine)
    added = add_missing_columns(engine, Base.metadata)
    if added:
        logger.warning("auth: в базу добавлены колонки %s", ", ".join(added))


def seed() -> None:
    init_schema()
    with SessionLocal() as s:
        if s.scalars(select(User)).first():
            return
        admins = Group(name="admins")
        users = Group(name="users")
        admins.permissions.append(Permission(code="admin.panel", title="Доступ к админке", app="admin"))
        demo = [
            User(username="admin", password_hash=hash_pw("admin123"), display_name="Администратор", groups=[admins]),
            User(username="ivan", password_hash=hash_pw("ivan123"), display_name="Иван Петров", groups=[users]),
        ]
        if AUTH_MODE == "ldap":
            # в LDAP-режиме пароли не храним: записи нужны как шаблон групп для админки
            for d in demo:
                d.password_hash = ""
        s.add_all(demo)
        s.commit()


def user_perms(u: User) -> list[str]:
    return sorted({p.code for g in u.groups for p in g.permissions})


app = FastAPI(title="auth")


class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/login")
def login(body: LoginIn, request: Request):
    """Вход: local — сверяем хеш из таблицы, ldap — bind в каталоге. Выпускаем JWT."""
    key = f"{body.username}@{request.client.host if request.client else '?'}"
    if _too_many_fails(key):
        raise HTTPException(status_code=429, detail="Слишком много попыток, подождите минуту")
    try:
        user_id = _authenticate(body.username, body.password)
    except LdapUnavailable:
        raise HTTPException(status_code=503, detail="Сервер аутентификации временно недоступен")
    if user_id is None:
        _record_fail(key)
        raise HTTPException(status_code=401, detail="Неверный логин или пароль")
    with SessionLocal() as s:
        u = s.get(User, user_id)
        return {
            "access_token": issue_token(u.id, u.username, [g.name for g in u.groups], user_perms(u)),
            "display_name": u.display_name,
        }


def _authenticate(username: str, password: str) -> int | None:
    """Проверяет учётные данные и возвращает id локального пользователя либо None."""
    if AUTH_MODE == "ldap":
        if not _ldap.s.configured:
            logger.error("AUTH_MODE=ldap, но LDAP_URL/LDAP_BASE_DN/LDAP_BIND_DN не заданы")
            raise LdapUnavailable("LDAP не настроен")
        info = _ldap.authenticate(username, password)
        if info is None:
            return None
        return provision_ldap_user(info, _ldap.local_groups(info["ldap_groups"]))
    with SessionLocal() as s:
        u = s.scalar(select(User).where(User.username == username))
        if u is None or u.source == "ldap" or not verify_pw(password, u.password_hash):
            return None
        return u.id


@app.get("/me")
def me(user: dict = Depends(get_current_user)):
    with SessionLocal() as s:
        u = s.get(User, user.get("uid"))
        return {"user": user, "display_name": u.display_name if u else user["sub"]}


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok", "app": "auth"}


# ---- регистрация прав от приложений (только для сервисов платформы) ----

class PermIn(BaseModel):
    code: str
    title: str = ""
    app: str = ""


@app.post("/internal/permissions")
def register_permissions(items: list[PermIn], _internal=Depends(require_internal)):
    """Приложения объявляют свои права; новые автоматически выдаются группе admins."""
    with SessionLocal() as s:
        admins = s.scalar(select(Group).where(Group.name == "admins"))
        for item in items:
            if s.scalar(select(Permission).where(Permission.code == item.code)):
                continue
            p = Permission(code=item.code, title=item.title, app=item.app)
            s.add(p)
            if admins is not None:
                admins.permissions.append(p)
        s.commit()
    return {"ok": True}


# ---- админка RBAC (только с правом admin.panel) ----

def _group_out(g: Group) -> dict:
    return {"id": g.id, "name": g.name, "permissions": [p.code for p in g.permissions]}


def _user_out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "display_name": u.display_name, "email": u.email,
            "source": u.source, "groups": [g.name for g in u.groups]}


@app.get("/admin/users")
def list_users(user: dict = Depends(require_permission("admin.panel"))):
    with SessionLocal() as s:
        return {"users": [_user_out(u) for u in s.scalars(select(User)).unique().all()]}


class GroupsIn(BaseModel):
    groups: list[str]


@app.put("/admin/users/{user_id}/groups")
def set_user_groups(user_id: int, body: GroupsIn, user: dict = Depends(require_permission("admin.panel"))):
    with SessionLocal() as s:
        u = s.get(User, user_id)
        if u is None:
            raise HTTPException(404, "Пользователь не найден")
        groups = list(s.scalars(select(Group).where(Group.name.in_(body.groups))).unique().all())
        unknown = sorted(set(body.groups) - {g.name for g in groups})
        if unknown:
            raise HTTPException(400, f"Неизвестные группы: {', '.join(unknown)}")
        u.groups = groups
        s.commit()
        return _user_out(u)


@app.get("/admin/groups")
def list_groups(user: dict = Depends(require_permission("admin.panel"))):
    with SessionLocal() as s:
        return {"groups": [_group_out(g) for g in s.scalars(select(Group)).unique().all()]}


class GroupIn(BaseModel):
    name: str


@app.post("/admin/groups")
def create_group(body: GroupIn, user: dict = Depends(require_permission("admin.panel"))):
    with SessionLocal() as s:
        if s.scalar(select(Group).where(Group.name == body.name)):
            raise HTTPException(400, "Группа уже существует")
        g = Group(name=body.name)
        s.add(g)
        s.commit()
        return _group_out(g)


class PermsIn(BaseModel):
    permissions: list[str]


@app.put("/admin/groups/{group_id}/permissions")
def set_group_perms(group_id: int, body: PermsIn, user: dict = Depends(require_permission("admin.panel"))):
    with SessionLocal() as s:
        g = s.get(Group, group_id)
        if g is None:
            raise HTTPException(404, "Группа не найдена")
        g.permissions = list(s.scalars(select(Permission).where(Permission.code.in_(body.permissions))).all())
        s.commit()
        return _group_out(g)


@app.get("/admin/permissions")
def list_permissions(user: dict = Depends(require_permission("admin.panel"))):
    with SessionLocal() as s:
        return {"permissions": [
            {"id": p.id, "code": p.code, "title": p.title, "app": p.app}
            for p in s.scalars(select(Permission)).all()
        ]}


seed()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8001")))
