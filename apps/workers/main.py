# Точка входа приложения Workers: PORT и фабрика для автодискавери.
PORT = 8005


def create_app():
    from fastapi import FastAPI

    from .app import WorkersApp, init_db

    init_db()
    app = FastAPI(title="workers")
    # Порт передаётся в приложение: по нему gateway обращается к сервису.
    WorkersApp(port=PORT).mount(app)
    return app
