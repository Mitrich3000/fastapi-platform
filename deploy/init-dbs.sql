-- Выполняется один раз при первом запуске контейнера Postgres:
-- отдельная база для каждого сервиса (схемы таблиц у сервисов не пересекаются).
CREATE DATABASE auth;
CREATE DATABASE docs;
CREATE DATABASE nets;
CREATE DATABASE workers;
