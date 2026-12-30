"""Точка входа приложения Сетевое оборудование: PORT и фабрика для автодискавери."""
PORT = 8004


def create_app():
    from fastapi import FastAPI

    from .app import NetsApp, init_db

    init_db()
    app = FastAPI(title="nets")
    # Порт передаётся в приложение: по нему gateway обращается к сервису.
    NetsApp(port=PORT).mount(app)
    return app
