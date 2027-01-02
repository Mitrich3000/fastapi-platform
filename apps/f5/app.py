"""Приложение «Балансировщики» (F5): публикации GTM/LTM.

Работает с таблицей cmdb.net_f5_publications в Postgres (структура задана
в самой базе, приложение её не пересоздаёт). Для локального демо без
DATABASE_URL создаётся такая же таблица в SQLite без схемы.

Записи не удаляются физически: DELETE ставит deleted_at, такие записи
скрыты из списков по умолчанию и возвращаются переключателем.
"""
import base64
import json
import os
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Enum, Numeric, String, UniqueConstraint, func, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from shared.baseapp import BaseApp
from shared.db import add_missing_columns, make_engine
from shared.deps import require_permission

engine, SessionLocal = make_engine("sqlite:///f5.db", app_name="f5")
IS_POSTGRES = engine.dialect.name == "postgresql"
SCHEMA = "cmdb" if IS_POSTGRES else None

# Варианты типа cmdb.role_type. Если в базе они другие — задайте F5_ROLES=ACTIVE,STANDBY,...
ROLES = [r.strip() for r in os.getenv("F5_ROLES", "ACTIVE,STANDBY").split(",") if r.strip()]
DEFAULT_ROLE = "STANDBY"


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Publication(Base):
    __tablename__ = "net_f5_publications"
    __table_args__ = (
        UniqueConstraint("net_device_id", "fqdn", "ltm_vs", name="net_f5_publications_unique"),
        {"schema": SCHEMA},
    )

    # первичного ключа id в таблице нет: запись однозначно задаётся тройкой
    # (net_device_id, fqdn, ltm_vs) — она же ограничение net_f5_publications_unique
    net_device_id: Mapped[int] = mapped_column(primary_key=True)
    fqdn: Mapped[str] = mapped_column(String(255), primary_key=True)
    gtm_pool: Mapped[str] = mapped_column(String(255))
    ltm_vs: Mapped[str] = mapped_column(String(255), primary_key=True)
    # numeric в Postgres; в API передаём целое число соединений
    total_connections: Mapped[int] = mapped_column(Numeric(18, 2))
    created_at: Mapped[datetime | None] = mapped_column(server_default=func.current_timestamp())
    updated_at: Mapped[datetime | None] = mapped_column()
    deleted_at: Mapped[datetime | None] = mapped_column()
    # cmdb.role_type в Postgres; в демо на SQLite — обычная строка
    role: Mapped[str | None] = mapped_column(
        Enum(*ROLES, name="role_type", schema=SCHEMA, create_type=False, validate_strings=True)
        .with_variant(String(32), "sqlite"),
        default=DEFAULT_ROLE,
        server_default=text(f"'{DEFAULT_ROLE}'"),
    )


def init_db() -> None:
    """Создаёт таблицу для демо на SQLite; в Postgres таблица уже есть."""
    if IS_POSTGRES:
        with engine.begin() as conn:
            conn.execute(text("CREATE SCHEMA IF NOT EXISTS cmdb"))
    Base.metadata.create_all(engine)
    add_missing_columns(engine, Base)
    if IS_POSTGRES:
        return
    with SessionLocal() as s:
        if s.scalar(select(func.count()).select_from(Publication)):
            return
        s.add_all([
            Publication(net_device_id=101, fqdn="portal.corp.local", gtm_pool="pool_portal", ltm_vs="/Common/portal_vs",
                        total_connections=1420, role="ACTIVE"),
            Publication(net_device_id=101, fqdn="api.corp.local", gtm_pool="pool_api", ltm_vs="/Common/api_vs",
                        total_connections=318, role="ACTIVE"),
            Publication(net_device_id=102, fqdn="portal.corp.local", gtm_pool="pool_portal", ltm_vs="/Common/portal_vs",
                        total_connections=0, role="STANDBY"),
            Publication(net_device_id=103, fqdn="files.corp.local", gtm_pool="pool_files", ltm_vs="/Common/files_vs",
                        total_connections=77, role="ACTIVE"),
        ])
        s.commit()


class PublicationIn(BaseModel):
    net_device_id: int = Field(gt=0, description="ID сетевого устройства")
    fqdn: str = Field(min_length=1, max_length=255)
    gtm_pool: str = Field(min_length=1, max_length=255)
    ltm_vs: str = Field(min_length=1, max_length=255)
    total_connections: int = Field(ge=0)
    role: str = DEFAULT_ROLE

    @field_validator("fqdn", "gtm_pool", "ltm_vs")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("не должно быть пустым")
        return v


def id_of(p: Publication) -> str:
    """Идентификатор записи для API: закодированный составной ключ (устойчивый и непрозрачный)."""
    raw = json.dumps([p.net_device_id, p.fqdn, p.ltm_vs], ensure_ascii=False)
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def find_by_id(s, record_id: str) -> Publication | None:
    try:
        padded = record_id + "=" * (-len(record_id) % 4)
        device, fqdn, ltm_vs = json.loads(base64.urlsafe_b64decode(padded))
        if not isinstance(device, int) or not isinstance(fqdn, str) or not isinstance(ltm_vs, str):
            return None
    except (ValueError, TypeError):
        return None
    return s.get(Publication, (device, fqdn, ltm_vs))


def out(p: Publication) -> dict:
    return {
        "id": id_of(p),
        "net_device_id": p.net_device_id,
        "fqdn": p.fqdn,
        "gtm_pool": p.gtm_pool,
        "ltm_vs": p.ltm_vs,
        "total_connections": int(p.total_connections or 0),
        "role": p.role,
        "created_at": p.created_at.isoformat(timespec="seconds") if p.created_at else None,
        "updated_at": p.updated_at.isoformat(timespec="seconds") if p.updated_at else None,
        "deleted_at": p.deleted_at.isoformat(timespec="seconds") if p.deleted_at else None,
    }


def key_of(body: PublicationIn) -> dict:
    return {"net_device_id": body.net_device_id, "fqdn": body.fqdn, "ltm_vs": body.ltm_vs}


def find_duplicate(s, body: PublicationIn, exclude_id: int | None = None) -> Publication | None:
    """Существующая запись с тем же уникальным ключом (устройство, fqdn, виртуальный сервер)."""
    k = key_of(body)
    q = select(Publication).where(
        Publication.net_device_id == k["net_device_id"], Publication.fqdn == k["fqdn"], Publication.ltm_vs == k["ltm_vs"],
    )
    return s.scalars(q).first()


def not_found() -> HTTPException:
    return HTTPException(404, "Запись не найдена")


class F5App(BaseApp):
    name = "f5"
    title = "Балансировщики"

    def manifest(self) -> dict:
        return {
            "name": "f5",
            "title": "Балансировщики",
            "version": "1.0.0",
            "menu": [
                {
                    "path": "/f5",
                    "api": "/api/f5/publications",
                    "icon": "layers",
                    "order": 10,
                    "permission": "f5.view",
                    "component": "generic",
                }
            ],
            "permissions": [
                {"code": "f5.view", "title": "Просмотр: Балансировщики"},
                {"code": "f5.edit", "title": "Редактирование: Балансировщики"},
            ],
            "admin": [
                {
                    "model": "Publication",
                    "table": "net_f5_publications",
                    "fields": ["net_device_id", "fqdn", "gtm_pool", "ltm_vs", "total_connections", "role"],
                    "actions": ["view", "create", "edit", "delete"],
                }
            ],
        }

    def api(self):
        router = APIRouter(prefix="/api/f5")

        @router.get("/publications")
        def list_publications(
            include_deleted: bool = Query(False, description="Показать и помеченные как удалённые"),
            user: dict = Depends(require_permission("f5.view")),
        ):
            q = select(Publication).order_by(Publication.net_device_id, Publication.fqdn, Publication.ltm_vs)
            if not include_deleted:
                q = q.where(Publication.deleted_at.is_(None))
            with SessionLocal() as s:
                return [out(p) for p in s.scalars(q).all()]

        @router.get("/publications/{record_id}")
        def get_publication(record_id: str, user: dict = Depends(require_permission("f5.view"))):
            with SessionLocal() as s:
                p = find_by_id(s, record_id)
                if p is None:
                    raise not_found()
                return out(p)

        @router.post("/publications", status_code=201)
        def create_publication(body: PublicationIn, user: dict = Depends(require_permission("f5.edit"))):
            if body.role not in ROLES:
                raise HTTPException(422, f"Недопустимая роль {body.role!r}; допустимы: {', '.join(ROLES)}")
            with SessionLocal() as s:
                existing = find_duplicate(s, body)
                if existing is not None and existing.deleted_at is None:
                    raise HTTPException(409, "Запись с таким устройством, fqdn и виртуальным сервером уже существует")
                if existing is not None:
                    # запись была помечена как удалённая — восстанавливаем её с новыми значениями
                    existing.gtm_pool = body.gtm_pool
                    existing.total_connections = body.total_connections
                    existing.role = body.role
                    existing.updated_at = now()
                    existing.deleted_at = None
                    s.commit()
                    return out(existing)
                p = Publication(**key_of(body), gtm_pool=body.gtm_pool,
                                total_connections=body.total_connections, role=body.role, updated_at=now())
                s.add(p)
                s.commit()
                return out(p)

        @router.put("/publications/{record_id}")
        def update_publication(record_id: str, body: PublicationIn, user: dict = Depends(require_permission("f5.edit"))):
            if body.role not in ROLES:
                raise HTTPException(422, f"Недопустимая роль {body.role!r}; допустимы: {', '.join(ROLES)}")
            with SessionLocal() as s:
                p = find_by_id(s, record_id)
                if p is None or p.deleted_at is not None:
                    raise not_found()
                old_key = (p.net_device_id, p.fqdn, p.ltm_vs)
                dup = find_duplicate(s, body)
                if dup is not None and dup.deleted_at is None and (dup.net_device_id, dup.fqdn, dup.ltm_vs) != old_key:
                    raise HTTPException(409, "Запись с таким устройством, fqdn и виртуальным сервером уже существует")
                if (body.net_device_id, body.fqdn, body.ltm_vs) != old_key:
                    raise HTTPException(422, "Изменять устройство, fqdn и виртуальный сервер нельзя: удалите запись и создайте новую")
                p.gtm_pool = body.gtm_pool
                p.total_connections = body.total_connections
                p.role = body.role
                p.updated_at = now()
                s.commit()
                return out(p)

        @router.delete("/publications/{record_id}")
        def delete_publication(record_id: str, user: dict = Depends(require_permission("f5.edit"))):
            """Помечает запись удалённой (deleted_at); физически данные остаются."""
            with SessionLocal() as s:
                p = find_by_id(s, record_id)
                if p is None or p.deleted_at is not None:
                    raise not_found()
                p.deleted_at = now()
                p.updated_at = now()
                s.commit()
                return {"ok": True}

        @router.post("/publications/{record_id}/restore", status_code=200)
        def restore_publication(record_id: str, user: dict = Depends(require_permission("f5.edit"))):
            with SessionLocal() as s:
                p = find_by_id(s, record_id)
                if p is None or p.deleted_at is None:
                    raise not_found()
                p.deleted_at = None
                p.updated_at = now()
                s.commit()
                return out(p)

        return router
