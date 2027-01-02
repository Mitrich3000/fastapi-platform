# Точка входа приложения Балансировщики: PORT и фабрика для автодискавери.
PORT = 8003


def create_app():
    from fastapi import FastAPI

    from .app import F5App, init_db

    init_db()
    app = FastAPI(title="Балансировщики")
    # Порт передаётся в приложение: по нему gateway обращается к сервису.
    F5App(port=PORT).mount(app)
    return app
