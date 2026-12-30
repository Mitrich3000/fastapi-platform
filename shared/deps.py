"""Общие зависимости FastAPI: текущий пользователь, проверка прав, сервисные вызовы."""
import hmac
import os
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import shared.security as security

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if cred is None:
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    try:
        payload = security.decode_token(cred.credentials)
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Токен невалиден или просрочен")
    if not isinstance(payload.get("perms"), list) or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Токен неполный")
    return payload


def require_permission(code: str):
    """Фабрика зависимости: эндпоинт доступен только с правом code."""
    async def checker(user: dict = Depends(get_current_user)) -> dict:
        if code not in user.get("perms", []):
            raise HTTPException(status_code=403, detail=f"Нет права {code}")
        return user

    return checker


def require_internal(x_internal_token: Annotated[str | None, Header()] = None) -> None:
    """Защита сервисных эндпоинтов (/internal/*): общий секрет из INTERNAL_TOKEN.

    Без заданного INTERNAL_TOKEN эндпоинты закрыты (503), чтобы демо не
    оставалось открытым случайно.
    """
    expected = os.getenv("INTERNAL_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="INTERNAL_TOKEN не настроен")
    if not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
        raise HTTPException(status_code=403, detail="Неверный внутренний токен")
