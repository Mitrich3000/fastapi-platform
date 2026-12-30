"""Точка входа приложения Документы: PORT и фабрика для автодискавери."""
PORT = 8003


def create_app():
    from fastapi import FastAPI

    from .app import DocsApp, init_db

    init_db()
    app = FastAPI(title="docs")
    # Порт передаётся в приложение: по нему gateway обращается к сервису.
    DocsApp(port=PORT).mount(app)
    return app
