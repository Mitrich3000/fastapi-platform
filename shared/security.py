"""Выпуск и проверка JWT-токенов платформы.

В демо используется HS256 с общим секретом (переменная AUTH_JWT_SECRET).
Для кластера переключитесь на RS256 + JWKS: auth держит приватный ключ,
остальные сервисы проверяют подпись по публичному из AUTH_JWKS_URL.
"""
import os
import secrets
import sys
import time
import uuid

import jwt

ALGORITHM = "HS256"


def _load_secret() -> str:
    """Секрет подписи из AUTH_JWT_SECRET.

    Если переменная не задана — генерируется случайный (токены перестанут
    действовать после перезапуска auth), и об этом пишется предупреждение.
    """
    value = os.getenv("AUTH_JWT_SECRET", "")
    if value:
        return value
    print("[auth] ВНИМАНИЕ: AUTH_JWT_SECRET не задан — используется случайный секрет (только для демо)",
          file=sys.stderr)
    return secrets.token_hex(32)


SECRET = _load_secret()
ACCESS_TTL = 900  # 15 минут: короткий access-токен, права подтянутся после refresh


def issue_token(user_id: int, username: str, groups: list[str], perms: list[str]) -> str:
    """Выпускает access-токен с правами, вычисленными на момент входа."""
    now = int(time.time())
    payload = {
        "sub": username,          # логин (из LDAP)
        "uid": user_id,           # локальный id пользователя
        "groups": groups,         # локальные группы RBAC
        "perms": sorted(set(perms)),  # плоский список прав из групп
        "iat": now,
        "exp": now + ACCESS_TTL,
        "jti": uuid.uuid4().hex,  # для отзыва и логов
    }
    return jwt.encode(payload, SECRET, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    """Бросает jwt.PyJWTError, если токен невалиден или просрочен."""
    payload = jwt.decode(
        token, SECRET, algorithms=[ALGORITHM],
        options={"require": ["sub", "uid", "perms", "exp", "iat"]},
    )
    if not isinstance(payload["perms"], list):
        raise jwt.InvalidTokenError("perms должен быть списком")
    return payload
