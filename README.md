# FastAPI Platform Demo

Демо-платформа: gateway + auth + независимо развёртываемые приложения.
Запускается локально без Docker одной командой.

## Быстрый старт

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run_demo.py
```

| Сервис | Порт | Что даёт |
| --- | --- | --- |
| auth | 8001 | вход (LDAP-заглушка), группы, права, JWT |
| gateway | 8002 | реестр манифестов, /api/me/menu, прокси к приложениям |
| docs | 8003 | приложение «Документы» (CRUD, свои таблицы) |
| nets | 8004 | приложение «Сетевое оборудование» |

Пользователи: admin/admin123 (все права), ivan/ivan123 (только чтение).

Веб-интерфейс (Vue 3) лежит в папке `frontend`:

```bash
cd frontend && npm install && npm run dev    # http://localhost:5173
```

Подробнее: [frontend/README.md](frontend/README.md).

При запуске `run_demo.py` сам генерирует два секрета (`INTERNAL_TOKEN` и
`AUTH_JWT_SECRET`) и передаёт их всем процессам; для ручного запуска сервисов
задайте их в окружении, иначе `/internal/*` ответит 503.

## Переменные окружения

| Переменная | Кто читает | Назначение |
| --- | --- | --- |
| `INTERNAL_TOKEN` | все | секрет для `/internal/register` и `/internal/permissions` |
| `AUTH_JWT_SECRET` | все | секрет подписи JWT (HS256); без него auth генерирует случайный |
| `AUTH_URL`, `REGISTRY_URL` | приложения | адреса auth и gateway (по умолчанию 127.0.0.1:8001/8002) |
| `APP_BASE_URL` | приложения | адрес, по которому gateway обращается к сервису (по умолчанию `http://127.0.0.1:<PORT>`) |
| `AUTH_DB` | auth | путь к SQLite-файлу auth (по умолчанию `auth.db`) |
| `MANIFEST_TTL` | gateway | секунд без heartbeat, после которых приложение считается недоступным |
| `LOGIN_MAX_FAILS` | auth | ошибок входа в минуту на логин до временной блокировки (5) |

## Тесты

```bash
pip install -r requirements-dev.txt
pytest
```

Покрыты: вход и лимит попыток, RBAC, защита `/internal/*`, CRUD приложений,
меню, прокси и его ошибки (502/504), генерация приложений через `create_app.py`.

## Проверка RBAC

1. Под ivan: GET http://127.0.0.1:8002/api/nets/devices с Bearer-токеном
   вернёт 403 (нет права nets.view).
2. Под admin выдайте право: PUT /admin/groups/2/permissions
   с {"permissions": ["docs.view", "docs.edit", "nets.view", "nets.edit"]}.
3. Перезайдите под ivan — пункт «Сетевое оборудование» появится в меню,
   а запросы вернут данные. Права зашиты в токен, поэтому нужен перезаход.

## Автодискавери

run_demo.py сканирует apps/ и запускает каждый пакет, у которого в
main.py есть `PORT` и `create_app()`. Посторонние папки без фабрики
пропускаются с сообщением в лог — демо не сломается. Если один из
сервисов упадёт, остальные будут остановлены, чтобы демо не работало
наполовину.

## Новое приложение — одна команда

```bash
python create_app.py tasks "Задачи"
python run_demo.py
```

Имя модуля — латиница в нижнем регистре, цифры и `_`; пробелы и дефисы
заменяются на `_` (`my-tasks` → `apps/my_tasks`), чтобы пакет можно было
импортировать. Сгенерированное приложение проверяется импортом: если
шаблон сломан, команда завершится с ошибкой.

Скрипт подбирает свободный порт (максимальный в apps/*/main.py + 1),
создаёт apps/tasks/ и values/tasks.yaml. Пункт меню, права и админ-модель
заявлены в манифесте — появятся автоматически. Останется заменить
заготовку модели Item в apps/tasks/app.py на свою.

## Схема JWT

| Claim | Пример | Назначение |
| --- | --- | --- |
| sub | ivan | логин (из LDAP) |
| uid | 2 | локальный id |
| groups | ["users"] | локальные группы RBAC |
| perms | ["docs.view"] | права из групп на момент выпуска |
| iat / exp | unix time | выпуск / срок (15 мин) |
| jti | hex | уникальный id токена (для логов; отзыва токенов пока нет) |

Смена прав подтянется только после нового входа: access-токен короткий
(15 минут), refresh-эндпоинта нет — по истечении токена нужно войти снова.

## Продакшен

- **Реестр.** В демо — словарь в памяти gateway. Для кластера перенесите в БД
  с heartbeat: приложение продлевает регистрацию, TTL очищает неактивные.
  `values/gateway.yaml` поэтому задаёт `replicas: 1`.
- **JWT.** Перейдите с HS256 на RS256 + JWKS: auth держит приватный ключ,
  остальные проверяют подпись по публичному ключу auth.
- **Пароли.** В демо PBKDF2-HMAC-SHA256 с солью; в продакшене — LDAP-bind (Secret).
- **Миграции.** Alembic init-контейнером или Job перед релизом.
- **Не реализовано в коде:** LDAP, RS256/JWKS, Postgres — код использует
  SQLite и не читает `DATABASE_URL`, `LDAP_*` из values-файлов; эти
  переменные подготовлены на будущее.

## Values для Kubernetes

values/auth.yaml, values/gateway.yaml, values/docs.yaml, values/nets.yaml —
образец под общий Helm-чарт: Deployment, Service, Ingress-правило и миграция.
Новое приложение = values-файл от create_app.py + helm install.
Секреты (`INTERNAL_TOKEN`, `AUTH_JWT_SECRET`) подключайте из Secret, а не
храните в values-файле.
