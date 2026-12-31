"""Вход через LDAP (каталог пользователей), используется сервисом auth.

Схема входа (bind + search + user bind):

1. Сервисная учётка (LDAP_BIND_DN / LDAP_BIND_PASSWORD) подключается к каталогу
   и ищет DN пользователя по фильтру LDAP_USER_FILTER.
2. Если пользователь найден, сервис выполняет bind от его имени с введённым
   паролем: пароль нигде не хранится и не проходит через нашу базу.
3. При успехе возвращаются атрибуты пользователя (имя, почта, группы).

Права и группы RBAC платформа хранит у себя: LDAP только подтверждает личность
и, при желании, переносит членство в группах (LDAP_GROUP_MAP).
"""
import logging
import os
import ssl
from urllib.parse import urlparse

from ldap3 import ALL, Tls, Connection, Server
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

logger = logging.getLogger("auth.ldap")


class LdapUnavailable(Exception):
    """Каталог недоступен или отвечает ошибкой — это не fault пользователя."""


class LdapSettings:
    def __init__(self) -> None:
        self.url = os.getenv("LDAP_URL", "").strip()
        self.base_dn = os.getenv("LDAP_BASE_DN", "").strip()
        self.bind_dn = os.getenv("LDAP_BIND_DN", "").strip()
        self.bind_password = os.getenv("LDAP_BIND_PASSWORD", "")
        self.user_filter = os.getenv("LDAP_USER_FILTER", "(sAMAccountName={login})")
        self.display_attr = os.getenv("LDAP_DISPLAY_ATTR", "displayName")
        self.mail_attr = os.getenv("LDAP_MAIL_ATTR", "mail")
        self.group_attr = os.getenv("LDAP_GROUP_ATTR", "memberOf")
        # "it-admins=admins, devs=users": группа каталога -> локальная группа RBAC
        self.group_map = {}
        for pair in os.getenv("LDAP_GROUP_MAP", "").split(","):
            if "=" in pair:
                src, dst = pair.split("=", 1)
                self.group_map[src.strip().lower()] = dst.strip()
        self.use_tls = os.getenv("LDAP_USE_TLS", "0") in ("1", "true", "yes")
        self.verify_cert = os.getenv("LDAP_VERIFY_CERT", "1") in ("1", "true", "yes")
        self.timeout = float(os.getenv("LDAP_TIMEOUT", "5"))

    @property
    def configured(self) -> bool:
        return bool(self.url and self.base_dn and self.bind_dn)


def check_login(login: str) -> str | None:
    """Логин не должен попадать в фильтр LDAP в сыром виде."""
    if not login or len(login) > 256 or any(c in login for c in "\x00\r\n"):
        return "Некорректный логин"
    return None


class LdapAuth:
    def __init__(self, settings: LdapSettings | None = None) -> None:
        self.s = settings or LdapSettings()

    def _server(self) -> Server:
        parsed = urlparse(self.s.url)
        scheme = (parsed.scheme or "ldap").lower()
        host = parsed.hostname
        port = parsed.port or (636 if scheme == "ldaps" else 389)
        use_ssl = scheme == "ldaps"
        tls = None
        if self.s.use_tls or use_ssl:
            tls = Tls(validate=ssl.CERT_REQUIRED if self.s.verify_cert else ssl.CERT_NONE)
        return Server(host, port=port, use_ssl=use_ssl, tls=tls, connect_timeout=self.s.timeout, get_info=ALL)

    def _connect_service(self) -> Connection:
        try:
            conn = Connection(self._server(), self.s.bind_dn, self.s.bind_password, auto_bind=True,
                              raise_exceptions=True, receive_timeout=self.s.timeout)
        except LDAPException as e:
            logger.error("LDAP: подключение сервисной учётки не удалось: %s", e)
            raise LdapUnavailable("Каталог LDAP недоступен") from e
        return conn

    def authenticate(self, login: str, password: str) -> dict | None:
        """Возвращает данные пользователя или None, если логин/пароль неверны.

        Бросает LdapUnavailable, если каталог недоступен.
        """
        if not password or check_login(login):
            return None

        # 1. Сервисная учётка ищет DN пользователя.
        try:
            with self._connect_service() as service:
                found = service.search(
                    search_base=self.s.base_dn,
                    search_filter=self.s.user_filter.format(login=escape_filter_chars(login)),
                    attributes=[self.s.display_attr, self.s.mail_attr, self.s.group_attr],
                )
                if not found or not service.entries:
                    return None
                entry = service.entries[0]
                attrs = dict(entry.entry_attributes_as_dict)
                user_dn = entry.entry_dn
        except LDAPException as e:
            logger.error("LDAP: поиск пользователя не удался: %s", e)
            raise LdapUnavailable("Ошибка поиска в каталоге LDAP") from e

        # 2. Проверка пароля — bind от имени самого пользователя. Пустой пароль
        #    LDAP считает анонимным bind, поэтому пустой пароль отклонён выше.
        try:
            with Connection(self._server(), user_dn, password, auto_bind=True, raise_exceptions=True,
                            receive_timeout=self.s.timeout):
                pass
        except LDAPException:
            return None

        def attr(name: str) -> str:
            value = attrs.get(name) or []
            return str(value[0]) if value else ""

        return {
            "username": login,
            "display_name": attr(self.s.display_attr) or login,
            "email": attr(self.s.mail_attr),
            "ldap_groups": [str(v) for v in (attrs.get(self.s.group_attr) or [])],
        }

    def local_groups(self, ldap_groups: list[str]) -> list[str]:
        """Переводит группы каталога в локальные группы RBAC по LDAP_GROUP_MAP.

        Атрибут memberOf обычно содержит DN вида "CN=it-admins,OU=Groups,DC=corp";
        сопоставление идёт по CN (без учёта регистра) или по полному значению.
        """
        result = []
        for raw in ldap_groups:
            keys = [raw.strip().lower()]
            if raw.upper().startswith("CN="):
                keys.append(raw[3:].split(",", 1)[0].strip().lower())
            for key in keys:
                local = self.s.group_map.get(key)
                if local and local not in result:
                    result.append(local)
        return result
