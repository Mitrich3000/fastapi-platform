"""Базовый класс приложения платформы.

Приложение наследует BaseApp, описывает манифест(), api() и монтируется
в FastAPI через mount(). При старте сервис регистрирует манифест в реестре
и объявляет права в auth (с ретраями, пока сервисы поднимаются).
"""
import asyncio
import contextlib
import os
from collections.abc import AsyncIterator

import httpx
from fastapi import FastAPI

from shared.manifest import validate_manifest

REGISTER_INTERVAL = 60  # секунд между heartbeat после успешной регистрации
REGISTER_RETRY = 2      # секунд между попытками, пока первая регистрация не удалась


class BaseApp:
    name: str = ""
    title: str = ""

    def __init__(self, port: int | None = None) -> None:
        # Порт нужен, чтобы gateway знал, куда проксировать запросы.
        self.port = port or int(os.getenv("PORT", "0"))

    def manifest(self) -> dict:
        raise NotImplementedError

    def api(self):
        raise NotImplementedError

    def admin_router(self):
        return None

    @property
    def auth_url(self) -> str:
        return os.getenv("AUTH_URL", "http://127.0.0.1:8001")

    @property
    def registry_url(self) -> str:
        return os.getenv("REGISTRY_URL", "http://127.0.0.1:8002")

    @property
    def base_url(self) -> str:
        """Адрес, по которому сам сервис принимает запросы (задаётся APP_BASE_URL)."""
        return os.getenv("APP_BASE_URL", f"http://127.0.0.1:{self.port}")

    def mount(self, app: FastAPI) -> None:
        errors = validate_manifest(self.manifest())
        if errors:
            raise ValueError(f"Манифест {self.name}: " + "; ".join(errors))

        @app.get("/health", include_in_schema=False)
        def health():
            return {"status": "ok", "app": self.name}

        app.include_router(self.api())
        admin = self.admin_router()
        if admin is not None:
            app.include_router(admin)

        # lifespan вместо устаревшего on_event: задача регистрации отменяется при остановке.
        app.router.lifespan_context = self._lifespan(app)

    def _lifespan(self, app: FastAPI):
        @contextlib.asynccontextmanager
        async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
            task = asyncio.create_task(self._register_loop())
            try:
                yield
            finally:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

        return lifespan

    async def _register_loop(self) -> None:
        """Регистрация с ретраями, затем heartbeat каждые REGISTER_INTERVAL секунд."""
        manifest = self.manifest()
        payload = {**manifest, "base_url": self.base_url}
        headers = {"X-Internal-Token": os.getenv("INTERNAL_TOKEN", "")}
        first_ok = False
        async with httpx.AsyncClient(timeout=3, headers=headers) as client:
            while True:
                try:
                    r = await client.post(f"{self.registry_url}/internal/register", json=payload)
                    r.raise_for_status()
                    a = await client.post(
                        f"{self.auth_url}/internal/permissions",
                        json=manifest["permissions"],
                    )
                    a.raise_for_status()
                    if not first_ok:
                        first_ok = True
                        print(f"[{self.name}] зарегистрирован: меню, права, админка")
                except Exception as e:  # noqa: BLE001 — в демо печатаем и повторяем
                    print(f"[{self.name}] регистрация: {e}")
                await asyncio.sleep(REGISTER_INTERVAL if first_ok else REGISTER_RETRY)
