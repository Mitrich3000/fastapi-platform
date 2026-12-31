"""Подключение к базе данных для сервисов платформы.

Источник данных задаётся переменной окружения DATABASE_URL:

    postgresql+psycopg://user:password@host:5432/dbname   — Postgres (продакшен)
    sqlite:///path/to/file.db                             — SQLite

Если DATABASE_URL не задана, используется SQLite-файл в текущей папке —
это режим локального демо, для продакшена он не предназначен.
"""
import os
import threading

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

_pool_lock = threading.Lock()
_engines: dict[str, Engine] = {}


def database_url(default_sqlite: str) -> str:
    url = os.getenv("DATABASE_URL", "").strip() or default_sqlite
    if url.startswith("postgres://"):  # старый формат libpq, SQLAlchemy его не понимает
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    return url


def is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


def make_engine(default_sqlite: str, app_name: str = "service"):
    """Возвращает (engine, SessionLocal) для сервиса.

    Один сервис может несколько раз запросить подключение (например, при
    импорте в тестах) — движок создаётся один раз на URL.
    """
    url = database_url(default_sqlite)
    with _pool_lock:
        engine = _engines.get(url)
        if engine is None:
            options = {"pool_pre_ping": True, "future": True}
            if is_sqlite(url):
                options["connect_args"] = {"check_same_thread": False}
            else:
                options.update(
                    pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
                    max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
                    pool_recycle=1800,  # переподключение не реже раза в 30 минут
                    connect_args={"connect_timeout": 5, "application_name": app_name},
                )
            engine = create_engine(url, **options)
            _engines[url] = engine
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def reset_engines() -> None:
    """Закрывает все движки (используется в тестах)."""
    with _pool_lock:
        for engine in _engines.values():
            engine.dispose()
        _engines.clear()
