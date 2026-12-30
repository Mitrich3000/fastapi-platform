"""Валидация манифеста приложения."""
import re

MENU_KEYS = {"path", "icon", "order", "permission", "component"}
PERM_KEYS = {"code", "title"}
ADMIN_KEYS = {"model", "table", "fields", "actions"}
NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def validate_manifest(m: dict) -> list[str]:
    """Возвращает список ошибок; пустой список — манифест корректен."""
    errors: list[str] = []

    for key in ("name", "title"):
        if not m.get(key):
            errors.append(f"нет ключа {key!r}")
    name = m.get("name")
    if isinstance(name, str) and not NAME_RE.match(name):
        errors.append(f"name {name!r}: только латиница в нижнем регистре, цифры и _")

    menu = m.get("menu")
    if not isinstance(menu, list) or not menu:
        errors.append("menu должен быть непустым списком")
    else:
        for i, item in enumerate(menu):
            if not isinstance(item, dict):
                errors.append(f"menu[{i}]: должен быть словарём")
                continue
            missing = MENU_KEYS - set(item)
            if missing:
                errors.append(f"menu[{i}]: нет ключей {', '.join(sorted(missing))}")

    perms = m.get("permissions")
    if not isinstance(perms, list) or not perms:
        errors.append("permissions должен быть непустым списком")
    else:
        for i, item in enumerate(perms):
            if not isinstance(item, dict):
                errors.append(f"permissions[{i}]: должен быть словарём")
                continue
            missing = PERM_KEYS - set(item)
            if missing:
                errors.append(f"permissions[{i}]: нет ключей {', '.join(sorted(missing))}")

    admin = m.get("admin")
    if not isinstance(admin, list) or not admin:
        errors.append("admin должен быть непустым списком")
    else:
        for i, item in enumerate(admin):
            if not isinstance(item, dict):
                errors.append(f"admin[{i}]: должен быть словарём")
                continue
            missing = ADMIN_KEYS - set(item)
            if missing:
                errors.append(f"admin[{i}]: нет ключей {', '.join(sorted(missing))}")

    # Права, на которые ссылается меню, должны быть объявлены самим приложением.
    if isinstance(menu, list) and isinstance(perms, list):
        declared = {p.get("code") for p in perms if isinstance(p, dict)}
        for i, item in enumerate(menu):
            if isinstance(item, dict) and item.get("permission") not in declared:
                errors.append(f"menu[{i}]: право {item.get('permission')!r} не объявлено в permissions")

    return errors
