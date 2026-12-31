"""Скаффолдер нового приложения платформы.

Использование:
    python create_app.py tasks "Задачи"

Создаёт apps/<имя>/ (__init__.py, app.py, main.py) и values/<имя>.yaml.
run_demo.py найдёт приложение сам (автодискавери): ручных правок не нужно.
Фронтенд тоже менять не нужно: пункт меню, маршруты и админ-модель
придут из манифеста. Повторный запуск по существующему имени ничего
не перетирает (без --force).

Имя модуля: латиница в нижнем регистре, цифры и подчёркивание. Прочие
символы (пробелы, дефисы) заменяются на "_", чтобы пакет можно было
импортировать как apps.<имя>.
"""
import argparse
import pathlib
import re
import subprocess
import sys

APPS_DIR = pathlib.Path("apps")
VALUES_DIR = pathlib.Path("values")
FIRST_PORT = 8003  # первый порт приложений (auth=8001, gateway=8002)

APP_TEMPLATE = '''\
# Приложение платформы: свои таблицы, свой движок БД, свой релиз.
# Платформе нужны только AUTH_URL и REGISTRY_URL (из переменных окружения).
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import String, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from shared.baseapp import BaseApp
from shared.db import add_missing_columns, make_engine
from shared.deps import require_permission

engine, SessionLocal = make_engine("sqlite:///{module}.db", app_name="{module}")  # DATABASE_URL → Postgres


class Base(DeclarativeBase):
    pass


# TODO: замените заготовку на вашу модель
class Item(Base):
    __tablename__ = "{module}_items"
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


class {cls}(BaseApp):
    name = "{module}"
    title = "{human}"

    def manifest(self) -> dict:
        return {{
            "name": "{module}",
            "title": "{human}",
            "version": "1.0.0",
            "menu": [
                {{
                    "path": "/{module}",
                    "api": "/api/{module}/items",
                    "icon": "folder",
                    "order": 50,
                    "permission": "{module}.view",
                    "component": "generic",
                }}
            ],
            "permissions": [
                {{"code": "{module}.view", "title": "Просмотр: {human}"}},
                {{"code": "{module}.edit", "title": "Редактирование: {human}"}},
            ],
            "admin": [
                {{
                    "model": "Item",
                    "table": "{module}_items",
                    "fields": ["title", "description", "status"],
                    "actions": ["view", "create", "edit", "delete"],
                }}
            ],
        }}

    def api(self):
        router = APIRouter(prefix="/api/{module}")

        def out(i: Item) -> dict:
            return {{"id": i.id, "title": i.title, "description": i.description, "status": i.status}}

        # Обработчики без async: синхронные вызовы БД FastAPI выполнит в пуле потоков.

        @router.get("/items")
        def list_items(user: dict = Depends(require_permission("{module}.view"))):
            with SessionLocal() as s:
                return [out(i) for i in s.scalars(select(Item)).all()]

        @router.post("/items", status_code=201)
        def create_item(body: ItemIn, user: dict = Depends(require_permission("{module}.edit"))):
            with SessionLocal() as s:
                i = Item(**body.model_dump())
                s.add(i)
                s.commit()
                return out(i)

        @router.get("/items/{{item_id}}")
        def get_item(item_id: int, user: dict = Depends(require_permission("{module}.view"))):
            with SessionLocal() as s:
                i = s.get(Item, item_id)
                if i is None:
                    raise HTTPException(404, "Не найдено")
                return out(i)

        @router.put("/items/{{item_id}}")
        def update_item(item_id: int, body: ItemIn, user: dict = Depends(require_permission("{module}.edit"))):
            with SessionLocal() as s:
                i = s.get(Item, item_id)
                if i is None:
                    raise HTTPException(404, "Не найдено")
                for k, v in body.model_dump().items():
                    setattr(i, k, v)
                s.commit()
                return out(i)

        @router.delete("/items/{{item_id}}")
        def delete_item(item_id: int, user: dict = Depends(require_permission("{module}.edit"))):
            with SessionLocal() as s:
                i = s.get(Item, item_id)
                if i is None:
                    raise HTTPException(404, "Не найдено")
                s.delete(i)
                s.commit()
                return {{"ok": True}}

        return router
'''

MAIN_TEMPLATE = '''\
# Точка входа приложения {human}: PORT и фабрика для автодискавери.
PORT = {port}


def create_app():
    from fastapi import FastAPI

    from .app import {cls}, init_db

    init_db()
    app = FastAPI(title="{module}")
    # Порт передаётся в приложение: по нему gateway обращается к сервису.
    {cls}(port=PORT).mount(app)
    return app
'''

VALUES_TEMPLATE = '''\
# {module}: приложение «{human}» (сгенерировано create_app.py)
name: {module}
image: registry.local/apps/{module}
tag: 0.1.0
port: 8000
ingressPath: /api/{module}
replicas: 1
resources:
  requests: {{ cpu: 100m, memory: 256Mi }}
env:
  AUTH_URL: http://auth.apps.svc:8000
  REGISTRY_URL: http://gateway.apps.svc:8000
  DATABASE_URL: <из Secret>   # postgresql://... — база приложения
  INTERNAL_TOKEN: <вставьте из Secret>          # тот же, что у auth и gateway
  APP_BASE_URL: http://{module}.apps.svc:8000   # адрес, по которому gateway обращается к сервису
'''


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def next_port() -> int:
    ports = [FIRST_PORT]
    for main in APPS_DIR.glob("*/main.py"):
        m = re.search(r"^PORT\s*=\s*(\d+)", main.read_text(encoding="utf-8"), re.M)
        if m:
            ports.append(int(m.group(1)))
    return max(ports) + 1


def check_import(module: str) -> str | None:
    """Импортирует сгенерированный модуль в отдельном процессе; возвращает текст ошибки или None."""
    r = subprocess.run(
        [sys.executable, "-c", f"import apps.{module}.app"],
        capture_output=True, text=True, cwd=pathlib.Path.cwd(),
    )
    return r.stderr.strip().splitlines()[-1] if r.returncode else None


def main() -> None:
    ap = argparse.ArgumentParser(description="Создать приложение платформы")
    ap.add_argument("name", help="имя модуля: латиница, цифры; прочие символы заменяются на _")
    ap.add_argument("human", help="человекочитаемое название для меню")
    ap.add_argument("--force", action="store_true", help="перезаписать существующие файлы")
    args = ap.parse_args()

    module = slugify(args.name)
    if not module or not re.match(r"^[a-z][a-z0-9_]*$", module):
        print(f"Имя {args.name!r} не подходит: нужна латиница, цифры и _, начинается с буквы")
        sys.exit(1)
    if module in ("me", "admin"):
        print(f"Имя {module!r} зарезервировано маршрутизацией gateway")
        sys.exit(1)

    target = APPS_DIR / module
    if target.exists() and not args.force:
        print(f"apps/{module} уже существует; с --force перезаписать")
        sys.exit(1)

    port = next_port()
    cls = "".join(p.capitalize() for p in module.split("_")) + "App"
    values = dict(module=module, cls=cls, human=args.human, port=port)

    target.mkdir(parents=True, exist_ok=True)
    (target / "__init__.py").write_text("", encoding="utf-8")
    (target / "app.py").write_text(APP_TEMPLATE.format(**values), encoding="utf-8")
    (target / "main.py").write_text(MAIN_TEMPLATE.format(**values), encoding="utf-8")
    VALUES_DIR.mkdir(exist_ok=True)
    (VALUES_DIR / f"{module}.yaml").write_text(VALUES_TEMPLATE.format(**values), encoding="utf-8")

    # Проверяем реальным импортом: компиляция ловит только синтаксические ошибки.
    error = check_import(module)
    if error:
        print(f"[!] Сгенерированное приложение не импортируется: {error}")
        sys.exit(1)

    print(f"Приложение создано: apps/{module} (порт {port}), values/{module}.yaml")
    print("Дальше:")
    print("  1. python run_demo.py — приложение зарегистрируется само")
    print("  2. права: группа admins получит их автоматически, остальным выдайте в админке")
    print(f"  3. замените модель Item в apps/{module}/app.py на свою")


if __name__ == "__main__":
    main()
