# Приложение платформы: свои таблицы, свой движок БД, свой релиз.
# Платформе нужны только AUTH_URL и REGISTRY_URL (из переменных окружения).
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import String, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from shared.baseapp import BaseApp
from shared.db import add_missing_columns, make_engine
from shared.deps import require_permission

engine, SessionLocal = make_engine("sqlite:///workers.db", app_name="workers")  # DATABASE_URL → Postgres, иначе SQLite (демо)


class Base(DeclarativeBase):
    pass


# TODO: замените заготовку на вашу модель
class Item(Base):
    __tablename__ = "workers_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(String(512), default="")
    status: Mapped[str] = mapped_column(String(32), default="active")


def init_db() -> None:
    Base.metadata.create_all(engine)
    add_missing_columns(engine, Base)  # новые поля моделей появляются в старой базе
    with SessionLocal() as s:
        if not s.scalars(select(Item)).first():
            s.add(Item(title="Демо-запись 1"))
            s.commit()


class ItemIn(BaseModel):
    title: str
    description: str = ""
    status: str = "active"


class WorkersApp(BaseApp):
    name = "workers"
    title = "Workers"

    def manifest(self) -> dict:
        return {
            "name": "workers",
            "title": "Workers",
            "version": "1.0.0",
            "menu": [
                {
                    "path": "/workers",
                    "api": "/api/workers/items",
                    "icon": "folder",
                    "order": 50,
                    "permission": "workers.view",
                    "component": "generic",
                }
            ],
            "permissions": [
                {"code": "workers.view", "title": "Просмотр: Workers"},
                {"code": "workers.edit", "title": "Редактирование: Workers"},
            ],
            "admin": [
                {
                    "model": "Item",
                    "table": "workers_items",
                    "fields": ["title", "description", "status"],
                    "actions": ["view", "create", "edit", "delete"],
                }
            ],
        }

    def api(self):
        router = APIRouter(prefix="/api/workers")

        def out(i: Item) -> dict:
            return {"id": i.id, "title": i.title, "description": i.description, "status": i.status}

        # Обработчики без async: синхронные вызовы БД FastAPI выполнит в пуле потоков.

        @router.get("/items")
        def list_items(user: dict = Depends(require_permission("workers.view"))):
            with SessionLocal() as s:
                return [out(i) for i in s.scalars(select(Item)).all()]

        @router.post("/items", status_code=201)
        def create_item(body: ItemIn, user: dict = Depends(require_permission("workers.edit"))):
            with SessionLocal() as s:
                i = Item(**body.model_dump())
                s.add(i)
                s.commit()
                return out(i)

        @router.get("/items/{item_id}")
        def get_item(item_id: int, user: dict = Depends(require_permission("workers.view"))):
            with SessionLocal() as s:
                i = s.get(Item, item_id)
                if i is None:
                    raise HTTPException(404, "Не найдено")
                return out(i)

        @router.put("/items/{item_id}")
        def update_item(item_id: int, body: ItemIn, user: dict = Depends(require_permission("workers.edit"))):
            with SessionLocal() as s:
                i = s.get(Item, item_id)
                if i is None:
                    raise HTTPException(404, "Не найдено")
                for k, v in body.model_dump().items():
                    setattr(i, k, v)
                s.commit()
                return out(i)

        @router.delete("/items/{item_id}")
        def delete_item(item_id: int, user: dict = Depends(require_permission("workers.edit"))):
            with SessionLocal() as s:
                i = s.get(Item, item_id)
                if i is None:
                    raise HTTPException(404, "Не найдено")
                s.delete(i)
                s.commit()
                return {"ok": True}

        return router
