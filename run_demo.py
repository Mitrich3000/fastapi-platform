"""Запуск демо-платформы одной командой: python run_demo.py

Auth и Gateway поднимаются на фиксированных портах (8001/8002),
приложения обнаруживаются автоматически: каждое приложение из apps/
с main.py, в котором есть PORT и create_app(), запускается uvicorn'ом.

Сервисные эндпоины (/internal/*) закрыты общим секретом INTERNAL_TOKEN,
а JWT подписывается секретом AUTH_JWT_SECRET. Для демо оба секрета
генерируются заново при каждом запуске и передаются всем процессам.
"""
import importlib
import os
import pkgutil
import secrets
import signal
import subprocess
import sys
import time

AUTH_PORT = int(os.getenv("AUTH_PORT", "8001"))
GATEWAY_PORT = int(os.getenv("GATEWAY_PORT", "8002"))


def discover_apps():
    """Возвращает [(имя, порт)] для всех приложений с create_app() и PORT."""
    import apps

    found = []
    for m in pkgutil.iter_modules(apps.__path__):
        try:
            mod = importlib.import_module(f"apps.{m.name}.main")
        except Exception as e:  # noqa: BLE001
            print(f"[!] {m.name}: не удалось импортировать — {type(e).__name__}: {e}")
            continue
        if hasattr(mod, "create_app") and hasattr(mod, "PORT"):
            found.append((m.name, mod.PORT))
        else:
            print(f"[!] {m.name}: нет create_app() или PORT — пропущен")
    return found


def main() -> None:
    apps = discover_apps()
    if not apps:
        print("В apps/ не найдено ни одного приложения (нужны PORT и create_app())")
        sys.exit(1)

    print(f"Найдено приложений: {len(apps)}")
    for name, port in apps:
        print(f"  {name:<8} apps.{name}.main:create_app  порт {port}")

    env = dict(os.environ)
    # В окружении может быть чужая DATABASE_URL (например, от другой системы) —
    # демо всегда работает на SQLite. Для Postgres используйте docker compose.
    if env.pop("DATABASE_URL", None):
        print("[i] DATABASE_URL из окружения проигнорирована: демо использует SQLite")
    env.update(
        INTERNAL_TOKEN=os.getenv("INTERNAL_TOKEN") or secrets.token_hex(16),
        AUTH_JWT_SECRET=os.getenv("AUTH_JWT_SECRET") or secrets.token_hex(32),
    )

    procs: list[tuple[str, subprocess.Popen]] = []
    commands = [
        ("auth", [sys.executable, "-m", "uvicorn", "auth.main:app", "--host", "127.0.0.1", "--port", str(AUTH_PORT)]),
        ("gateway", [sys.executable, "-m", "uvicorn", "gateway.main:app", "--host", "127.0.0.1", "--port", str(GATEWAY_PORT)]),
    ] + [
        (name, [sys.executable, "-m", "uvicorn", f"apps.{name}.main:create_app",
                "--factory", "--host", "127.0.0.1", "--port", str(port)])
        for name, port in apps
    ]

    def shutdown(*_):
        print("\nОстанавливаю сервисы...")
        for _, p in procs:
            if p.poll() is None:
                p.terminate()
        for _, p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        for name, cmd in commands:
            procs.append((name, subprocess.Popen(cmd, env=env)))
            print(f"[+] {name}: {cmd[-1]}")
    except OSError as e:
        print(f"[!] Не удалось запустить сервис: {e}")
        shutdown()

    print("\nДемо запущено. Ctrl+C — остановить всё.")
    print(f"  login:  http://127.0.0.1:{AUTH_PORT}/login  (admin/admin123, ivan/ivan123)")
    print(f"  menu:   http://127.0.0.1:{GATEWAY_PORT}/api/me/menu")
    for name, port in apps:
        print(f"  {name:<8} http://127.0.0.1:{port}/")

    # Следим за дочерними процессами: если один упал, останавливаем остальные.
    while True:
        time.sleep(1)
        for name, p in procs:
            code = p.poll()
            if code is not None:
                print(f"\n[!] Сервис {name} завершился с кодом {code} — останавливаю остальные")
                shutdown()


if __name__ == "__main__":
    main()
