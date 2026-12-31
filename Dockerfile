# Один образ для всех сервисов платформы; сервис выбирается при запуске.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Не запускаем сервис от root
RUN useradd --create-home --uid 10001 platform

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN chown -R platform:platform /app
USER platform

EXPOSE 8000

# SERVICE: auth | gateway | docs | nets | workers | <имя приложения из apps/>
# Для приложений из apps/ используется фабрика create_app.
CMD ["sh", "-c", " \
    case \"$SERVICE\" in \
      auth|gateway) exec uvicorn $SERVICE.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WORKERS:-1} --proxy-headers ;; \
      *) exec uvicorn apps/$SERVICE.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --workers ${WORKERS:-1} --proxy-headers ;; \
    esac"]
