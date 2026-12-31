"""Приложение «Сетевое оборудование» на платформе.

Свои таблицы, свой движок БД, свой релиз — платформе нужны только
AUTH_URL и REGISTRY_URL (обе берутся из переменных окружения).
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import String, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from shared.baseapp import BaseApp
from shared.db import add_missing_columns, make_engine
from shared.deps import require_permission

engine, SessionLocal = make_engine("sqlite:///nets.db", app_name="nets")  # DATABASE_URL → Postgres, иначе SQLite (демо)


class Base(DeclarativeBase):
    pass


class NetDevice(Base):
    __tablename__ = "net_devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    hostname: Mapped[str] = mapped_column(String(128))
    ip: Mapped[str] = mapped_column(String(64), default="")
    device_type: Mapped[str] = mapped_column(String(32), default="router")
    location: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(String(32), default="active")


def init_db() -> None:
    Base.metadata.create_all(engine)
    add_missing_columns(engine, Base)  # новые поля моделей появляются в старой базе
    with SessionLocal() as s:
        if s.scalars(select(NetDevice)).first():
            return
        s.add_all([
            NetDevice(hostname="core-rtr-01", ip="10.0.0.1", device_type="router", location="DC-1"),
            NetDevice(hostname="sw-office-02", ip="10.0.1.2", device_type="switch", location="Офис"),
            NetDevice(hostname="fw-edge-01", ip="10.0.0.254", device_type="firewall", location="DMZ", status="maintenance"),
        ])
        s.commit()


class DeviceIn(BaseModel):
    hostname: str
    ip: str = ""
    device_type: str = "router"
    location: str = ""
    status: str = "active"


class NetsApp(BaseApp):
    name = "nets"
    title = "Сетевое оборудование"

    def manifest(self) -> dict:
        return {
            "name": "nets",
            "title": "Сетевое оборудование",
            "version": "1.0.0",
            "menu": [
                {
                    "path": "/nets",
                    "api": "/api/nets/devices",
                    "icon": "grid",
                    "order": 20,
                    "permission": "nets.view",
                    "component": "generic",
                }
            ],
            "permissions": [
                {"code": "nets.view", "title": "Просмотр: Сетевое оборудование"},
                {"code": "nets.edit", "title": "Редактирование: Сетевое оборудование"},
            ],
            "admin": [
                {
                    "model": "NetDevice",
                    "table": "net_devices",
                    "fields": ["hostname", "ip", "device_type", "location", "status"],
                    "actions": ["view", "create", "edit", "delete"],
                }
            ],
        }

    def api(self):
        router = APIRouter(prefix="/api/nets")

        def out(d: NetDevice) -> dict:
            return {
                "id": d.id, "hostname": d.hostname, "ip": d.ip,
                "device_type": d.device_type, "location": d.location, "status": d.status,
            }

        # Обработчики объявлены без async: синхронные вызовы SQLite FastAPI
        # выполнит в пуле потоков и не заблокирует цикл событий.

        @router.get("/devices")
        def list_devices(user: dict = Depends(require_permission("nets.view"))):
            with SessionLocal() as s:
                return [out(d) for d in s.scalars(select(NetDevice)).all()]

        @router.post("/devices", status_code=201)
        def create_device(body: DeviceIn, user: dict = Depends(require_permission("nets.edit"))):
            with SessionLocal() as s:
                d = NetDevice(**body.model_dump())
                s.add(d)
                s.commit()
                return out(d)

        @router.get("/devices/{device_id}")
        def get_device(device_id: int, user: dict = Depends(require_permission("nets.view"))):
            with SessionLocal() as s:
                d = s.get(NetDevice, device_id)
                if d is None:
                    raise HTTPException(404, "Не найдено")
                return out(d)

        @router.put("/devices/{device_id}")
        def update_device(device_id: int, body: DeviceIn, user: dict = Depends(require_permission("nets.edit"))):
            with SessionLocal() as s:
                d = s.get(NetDevice, device_id)
                if d is None:
                    raise HTTPException(404, "Не найдено")
                for k, v in body.model_dump().items():
                    setattr(d, k, v)
                s.commit()
                return out(d)

        @router.delete("/devices/{device_id}")
        def delete_device(device_id: int, user: dict = Depends(require_permission("nets.edit"))):
            with SessionLocal() as s:
                d = s.get(NetDevice, device_id)
                if d is None:
                    raise HTTPException(404, "Не найдено")
                s.delete(d)
                s.commit()
                return {"ok": True}

        return router
