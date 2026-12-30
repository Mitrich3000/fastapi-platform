"""Gateway: реестр манифестов, меню пользователя, прокси к приложениям.

Реестр держит манифесты живых приложений: они сами регистрируются при старте
и продлевают регистрацию каждые 60 секунд (heartbeat). Меню пользователя
фильтруется по правам из JWT. Всё под /api/{app}/... проксируется на сервис.

Важно: реестр хранится в памяти процесса, поэтому gateway должен работать
в одну реплику (values/gateway.yaml). Для нескольких реплик перенесите
реестр в общее хранилище (Redis / БД).
"""
import contextlib
import os
import time
from collections.abc import AsyncIterator

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response

from shared.deps import get_current_user, require_internal, require_permission

MANIFEST_TTL = int(os.getenv("MANIFEST_TTL", "300"))  # секунд
REGISTRY: dict[str, dict] = {}

app = FastAPI(title="gateway")


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Один клиент на все запросы вместо создания нового на каждый прокси-вызов.
    async with httpx.AsyncClient(timeout=30) as client:
        app.state.http = client
        yield


app.router.lifespan_context = lifespan


def _alive(now: float) -> dict[str, dict]:
    """Манифесты, которые недавно продлевали регистрацию; устаревшие удаляются."""
    stale = [n for n, r in REGISTRY.items() if now - r["last_seen"] > MANIFEST_TTL]
    for n in stale:
        del REGISTRY[n]
    return REGISTRY


@app.post("/internal/register")
async def register(manifest: dict, _internal=Depends(require_internal)):
    name = manifest.get("name")
    base_url = manifest.get("base_url")
    if not isinstance(name, str) or not isinstance(base_url, str) or not base_url.startswith(("http://", "https://")):
        raise HTTPException(400, "Нужны name и base_url (http/https)")
    # имена "me" и "admin" заняты собственными маршрутами gateway
    if name in ("me", "admin"):
        raise HTTPException(400, f"Имя приложения {name!r} зарезервировано")
    payload = {k: v for k, v in manifest.items() if k != "base_url"}
    REGISTRY[name] = {"manifest": payload, "base_url": base_url.rstrip("/"), "last_seen": time.time()}
    return {"ok": True}


@app.get("/api/me/menu")
async def me_menu(user: dict = Depends(get_current_user)):
    perms = set(user.get("perms", []))
    items = []
    for name, rec in _alive(time.time()).items():
        for m in rec["manifest"].get("menu", []) or []:
            if m.get("permission") in perms:
                # title берётся из манифеста приложения, если пункт меню не задал свой
                items.append({"title": rec["manifest"].get("title", name), **m, "app": name})
    items.sort(key=lambda i: (i.get("order", 100), i.get("path", "")))
    return {"items": items}


@app.get("/api/admin/registry")
async def registry_view(user: dict = Depends(require_permission("admin.panel"))):
    return {"apps": [
        {"name": n, "base_url": r["base_url"], "manifest": r["manifest"]}
        for n, r in sorted(_alive(time.time()).items())
    ]}


@app.api_route("/api/{app_name}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy(app_name: str, path: str, request: Request):
    rec = REGISTRY.get(app_name)
    if rec is None or time.time() - rec["last_seen"] > MANIFEST_TTL:
        raise HTTPException(404, f"Приложение {app_name!r} не зарегистрировано")
    url = f"{rec['base_url']}/api/{app_name}/{path}"
    if request.url.query:
        url += f"?{request.url.query}"
    headers = {
        k: v for k, v in request.headers.items()
        if k.lower() in ("authorization", "content-type")
    }
    client: httpx.AsyncClient = request.app.state.http
    try:
        r = await client.request(request.method, url, content=await request.body(), headers=headers)
    except httpx.TimeoutException:
        raise HTTPException(504, f"Приложение {app_name!r} не ответило вовремя")
    except httpx.HTTPError:
        raise HTTPException(502, f"Приложение {app_name!r} недоступно")
    return Response(
        content=r.content,
        status_code=r.status_code,
        media_type=r.headers.get("content-type"),
        headers={"Cache-Control": "no-store"},
    )


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok", "app": "gateway", "apps": sorted(REGISTRY)}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8002")))
