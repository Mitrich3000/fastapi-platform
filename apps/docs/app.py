"""Приложение «Документы» на платформе.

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

engine, SessionLocal = make_engine("sqlite:///documents.db", app_name="docs")  # DATABASE_URL → Postgres, иначе SQLite (демо)


class Base(DeclarativeBase):
    pass


# TODO: замените заготовку на вашу модель
class Item(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), default="active")


def init_db() -> None:
    Base.metadata.create_all(engine)
    add_missing_columns(engine, Base)  # новые поля моделей появляются в старой базе
    with SessionLocal() as s:
        if s.scalars(select(Item)).first():
            return
        s.add_all([Item(title="Демо-запись 1"), Item(title="Демо-запись 2")])
        s.commit()


class ItemIn(BaseModel):
    title: str
    status: str = "active"


class DocsApp(BaseApp):
    name = "docs"
    title = "Документы"

    def manifest(self) -> dict:
        return {
            "name": "docs",
            "title": "Документы",
            "version": "1.0.0",
            "menu": [
                {
                    "path": "/docs",
                    "api": "/api/docs/items",
                    "icon": "folder",
                    "order": 10,
                    "permission": "docs.view",
                    "component": "generic",
                }
            ],
            "permissions": [
                {"code": "docs.view", "title": "Просмотр: Документы"},
                {"code": "docs.edit", "title": "Редактирование: Документы"},
            ],
            "admin": [
                {
                    "model": "Item",
                    "table": "documents",
                    "fields": ["title", "status"],
                    "actions": ["view", "create", "edit", "delete"],
                }
            ],
        }

    def api(self):
        router = APIRouter(prefix="/api/docs")

        def out(i: Item) -> dict:
            return {"id": i.id, "title": i.title, "status": i.status}

        # Обработчики объявлены без async: синхронные вызовы SQLite FastAPI
        # выполнит в пуле потоков и не заблокирует цикл событий.

        @router.get("/items")
        def list_items(user: dict = Depends(require_permission("docs.view"))):
            with SessionLocal() as s:
                return [out(i) for i in s.scalars(select(Item)).all()]

        @router.post("/items", status_code=201)
        def create_item(body: ItemIn, user: dict = Depends(require_permission("docs.edit"))):
            with SessionLocal() as s:
                i = Item(title=body.title, status=body.status)
                s.add(i)
                s.commit()
                return out(i)

        @router.get("/items/{item_id}")
        def get_item(item_id: int, user: dict = Depends(require_permission("docs.view"))):
            with SessionLocal() as s:
                i = s.get(Item, item_id)
                if i is None:
                    raise HTTPException(404, "Не найдено")
                return out(i)

        @router.put("/items/{item_id}")
        def update_item(item_id: int, body: ItemIn, user: dict = Depends(require_permission("docs.edit"))):
            with SessionLocal() as s:
                i = s.get(Item, item_id)
                if i is None:
                    raise HTTPException(404, "Не найдено")
                i.title, i.status = body.title, body.status
                s.commit()
                return out(i)

        @router.delete("/items/{item_id}")
        def delete_item(item_id: int, user: dict = Depends(require_permission("docs.edit"))):
            with SessionLocal() as s:
                i = s.get(Item, item_id)
                if i is None:
                    raise HTTPException(404, "Не найдено")
                s.delete(i)
                s.commit()
                return {"ok": True}

        return router
